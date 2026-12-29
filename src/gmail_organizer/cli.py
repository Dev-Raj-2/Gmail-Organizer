"""Command line entry point. Commands not built yet exit 1 and say which build step adds them."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import typer

from gmail_organizer import __version__, audit, auth, llm, paths, rules
from gmail_organizer.cache import Cache
from gmail_organizer.gmail import GmailClient, GmailError
from gmail_organizer.redact import guess_names, is_person, redact_sender, redact_subject
from gmail_organizer.sync import sync as sync_inbox

app = typer.Typer(
    help="Organize Gmail using metadata only. Dry run by default; nothing is ever deleted.",
    no_args_is_help=True,
)


def _not_yet(step: int) -> None:
    typer.echo(f"Not implemented yet (build step {step}).")
    raise typer.Exit(code=1)


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command()
def where() -> None:
    """Show where credentials, token and logs are kept."""
    typer.echo(f"config dir : {paths.config_dir()}")
    typer.echo(f"credentials: {paths.credentials_path()}")
    typer.echo(f"token      : {paths.token_path()}")
    typer.echo(f"audit log  : {paths.audit_log_path()}")
    typer.echo(f"cache      : {paths.cache_path()}")


@app.command()
def setup(
    modify: bool = typer.Option(
        False, "--modify", help="Also allow changing labels (needed by apply). Default: read-only."
    ),
) -> None:
    """Sign in to Gmail in your browser (one time). Read-only metadata access by default."""
    scopes = auth.MODIFY if modify else auth.READ
    try:
        store = auth.setup(scopes)
    except auth.AuthError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    level = "read and change labels" if modify else "read metadata only"
    typer.echo(f"Signed in ({level}). Token saved to the {store.name}.")


@app.command("list")
def list_messages(
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=500, help="How many messages."),
) -> None:
    """Show the newest inbox messages: date, sender and subject only."""
    for m in _fetch(limit):
        when = m.date.astimezone().strftime("%Y-%m-%d %H:%M") if m.date else "?"
        clip = "📎" if m.has_attachment else " "
        typer.echo(f"{when}  {clip} {m.sender_email[:32]:<32}  {m.subject[:80]}")


def _client(scopes=auth.READ) -> GmailClient:
    try:
        creds = auth.load_credentials(scopes)
    except auth.AuthError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    return GmailClient.from_credentials(creds)


def _progress(done: int, total: int) -> None:
    if total > 200 and (done % 200 < 20 or done == total):
        typer.echo(f"  fetched {done}/{total}", err=True)


def _fetch(limit: int | None, client: GmailClient | None = None):
    try:
        return (client or _client()).recent(limit, _progress)
    except GmailError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc


def _inbox(limit: int | None, full: bool, client: GmailClient | None = None):
    """Sync the local cache with Gmail, then return the inbox from it, newest first."""
    client = client or _client()
    try:
        with Cache() as cache:
            r = sync_inbox(client, cache, full=full, progress=_progress)
            if r.mode == "full":
                typer.echo(f"Full sync ({r.why}): {r.inbox} inbox messages cached.", err=True)
            elif r.mode == "incremental":
                typer.echo(
                    f"Synced changes: {r.fetched} fetched, {r.removed} left the inbox.", err=True
                )
            return cache.inbox(limit)
    except GmailError as exc:
        _fail(exc)


def _classifier(ruleset: rules.RuleSet, messages) -> rules.Classifier:
    """Rules first, then Gmail's own signals, then any saved AI suggestions."""
    with Cache() as cache:
        suggestions = cache.suggestions()
    return rules.Classifier(ruleset, rules.promotion_domains(messages), suggestions)


def _load_rules(path: Path | None) -> tuple[rules.RuleSet, str]:
    try:
        return rules.load_rules(path)
    except (ValueError, OSError) as exc:
        typer.echo(f"Could not load rules: {exc}", err=True)
        raise typer.Exit(code=1) from exc


@app.command("init-rules")
def init_rules(
    force: bool = typer.Option(False, "--force", help="Overwrite an existing rules.yaml."),
) -> None:
    """Copy the default rules into your config folder so you can edit them."""
    target = rules.user_rules_path()
    if target.exists() and not force:
        typer.echo(f"{target} already exists. Use --force to overwrite it.", err=True)
        raise typer.Exit(code=1)
    paths.ensure_config_dir()
    paths.write_private(target, rules.default_rules_text())
    typer.echo(f"Wrote {target}. Edit it, then run: gmail-organizer scan")


@app.command()
def scan(
    limit: int | None = typer.Option(
        None, "--limit", "-n", min=1, help="Only the newest N messages. Default: the whole inbox."
    ),
    rules_file: Path | None = typer.Option(None, "--rules", help="Rules file to use."),
    show_all: bool = typer.Option(False, "--all", help="Also list messages no rule matched."),
    full: bool = typer.Option(False, "--full", help="Re-read the whole inbox, ignoring the cache."),
) -> None:
    """Dry run: show which label each inbox message would get. Changes nothing."""
    ruleset, source = _load_rules(rules_file)
    messages = _inbox(limit, full)
    classifier = _classifier(ruleset, messages)
    counts: Counter[str] = Counter()
    typer.echo(
        f"Dry run on {len(messages)} inbox messages, rules from {source}. Nothing is changed.\n"
    )
    for m in messages:
        d = classifier.classify(m)
        name = d.label.gmail_name if d.label else "(unclassified)"
        counts[name] += 1
        if d.label is None and not show_all:
            continue
        typer.echo(
            f"{_paint(name)} {m.sender_email[:30]:<30} {m.subject[:50]:<50}  "
            + _dim(f"[{d.reason}]")
        )
    typer.echo("\nSummary:")
    for name, n in counts.most_common():
        typer.echo(f"  {_paint(name)} {n}")
    if counts["(unclassified)"] and not show_all:
        typer.echo("Unclassified messages are hidden; pass --all to list them.")


def _paint(name: str, width: int = 33) -> str:
    """A label name padded to ``width``, coloured on a terminal (plain text when piped)."""
    text = f"{name:<{width}}"
    if name.startswith("(unclassified"):
        return typer.style(text, dim=True)
    if name.endswith("/Review") or name.startswith("Review"):
        return typer.style(text, fg=typer.colors.YELLOW, bold=True)
    return typer.style(text, fg=typer.colors.CYAN)


def _dim(text: str) -> str:
    return typer.style(text, dim=True)


def _interactive() -> bool:
    return sys.stdin.isatty()


def _confirm(question: str) -> bool:
    """Ask y/N. Without a terminal (piped, or run by another tool), refuse rather than guess."""
    if not _interactive():
        typer.echo(
            "No terminal to ask for confirmation, so nothing was changed. "
            "Review the plan above, then rerun with --yes.",
            err=True,
        )
        return False
    return typer.confirm(question, default=False)


def _fail(exc: Exception) -> None:
    typer.echo(str(exc), err=True)
    raise typer.Exit(code=1) from exc


@app.command()
def apply(
    limit: int | None = typer.Option(
        None, "--limit", "-n", min=1, help="Only the newest N messages. Default: the whole inbox."
    ),
    rules_file: Path | None = typer.Option(None, "--rules", help="Rules file to use."),
    only: list[rules.Label] = typer.Option(
        [], "--label", "-l", help="Only apply this label (repeatable)."
    ),
    sender: str | None = typer.Option(
        None, "--sender", help="Only messages from this address or domain (e.g. airtel.com)."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Do not ask for confirmation."),
    full: bool = typer.Option(False, "--full", help="Re-read the whole inbox, ignoring the cache."),
) -> None:
    """Apply the labels scan proposes. Shows the plan and asks first; every change is logged."""
    ruleset, _ = _load_rules(rules_file)
    client = _client(auth.MODIFY)
    messages = _inbox(limit, full, client)
    classifier = _classifier(ruleset, messages)
    try:
        existing = client.list_labels()
    except GmailError as exc:
        _fail(exc)

    prefix = rules.PARENT_LABEL + "/"
    organizer = {lid: name for name, lid in existing.items() if name.startswith(prefix)}
    ours = audit.labels_set_by_us(audit.active_changes())

    # (label, Organizer label ids to take off) -> [(message, decision)]
    plan: dict[tuple[rules.Label, tuple[str, ...]], list[tuple]] = {}
    hand_labelled = 0
    for m in messages:
        d = classifier.classify(m)
        if d.label is None or (only and d.label not in only):
            continue
        if sender and not audit.sender_matches(m.sender_email, sender):
            continue
        current = {lid for lid in m.label_ids if lid in organizer}
        if current != ours.get(m.id, set()) & set(organizer):
            hand_labelled += 1  # you changed its Organizer label in Gmail: leave it alone
            continue
        target = existing.get(d.label.gmail_name)
        if current == {target}:
            continue  # already labelled
        plan.setdefault((d.label, tuple(sorted(current - {target}))), []).append((m, d))

    if hand_labelled:
        typer.echo(
            f"Skipped {hand_labelled} messages whose Organizer label you changed in Gmail yourself."
        )
    if not plan:
        typer.echo("Nothing to do: every matched message already has its label.")
        return
    total = sum(len(v) for v in plan.values())
    labels = sorted({label for label, _ in plan}, key=list(rules.Label).index)
    to_create = sorted(
        {n for n in [rules.PARENT_LABEL, *(lab.gmail_name for lab in labels)] if n not in existing}
    )
    typer.echo(
        f"Checked {len(messages)} messages. Plan (only Organizer labels change; nothing is "
        "archived or deleted):"
    )
    for label in labels:
        groups = [(removed, items) for (lab, removed), items in plan.items() if lab is label]
        n = sum(len(items) for _, items in groups)
        moved: Counter[str] = Counter()
        for removed, items in groups:
            for lid in removed:
                moved[organizer[lid].removeprefix(prefix)] += len(items)
        note = ", ".join(f"{k} from {name}" for name, k in moved.most_common())
        typer.echo(
            f"  {_paint(label.gmail_name)} {n:>5}" + (_dim(f"  (moving {note})") if note else "")
        )
    if to_create:
        typer.echo("New labels to create: " + ", ".join(to_create))
    if not yes and not _confirm(f"Change labels on {total} messages?"):
        typer.echo("Cancelled. Nothing was changed.")
        raise typer.Exit(code=1)

    run_id = audit.new_run_id()
    done = 0
    try:
        ids = client.ensure_labels([lab.gmail_name for lab in labels])
        for name in to_create:
            audit.write([audit.Entry(run_id, "create_label", reason=name)])
        for (label, removed), items in plan.items():
            label_id = ids[label.gmail_name]
            client.batch_modify([m.id for m, _ in items], add=[label_id], remove=list(removed))
            names = {label_id: label.gmail_name, **{lid: organizer[lid] for lid in removed}}
            audit.write(
                [
                    audit.Entry(
                        run_id,
                        "label",
                        message_id=m.id,
                        sender=m.sender_email,
                        subject=m.subject,
                        reason=d.reason,
                        labels_before=list(m.label_ids),
                        labels_after=[x for x in m.label_ids if x not in removed]
                        + ([] if label_id in m.label_ids else [label_id]),
                        label_names=names,
                    )
                    for m, d in items
                ]
            )
            done += len(items)
    except GmailError as exc:
        typer.echo(f"Stopped after {done} of {total} messages (run {run_id}).", err=True)
        _fail(exc)
    typer.secho(f"Labelled {done} messages.", fg=typer.colors.GREEN, bold=True, nl=False)
    typer.echo(f" Run id {run_id}. To reverse: gmail-organizer undo")


@app.command()
def undo(
    run: str | None = typer.Option(None, "--run", help="Reverse this run id."),
    all_runs: bool = typer.Option(False, "--all", help="Reverse every change not yet undone."),
    sender: str | None = typer.Option(
        None, "--sender", help="Reverse labels added to this address or domain, in any run."
    ),
    list_runs: bool = typer.Option(False, "--list", help="List apply runs and exit."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Do not ask for confirmation."),
) -> None:
    """Reverse label changes exactly. Default: the latest apply run."""
    entries = audit.read_all()
    summaries = audit.runs(entries)
    if list_runs:
        if not summaries:
            typer.echo("No apply runs recorded yet.")
        for r in summaries:
            if r.undone:
                state = "undone"
            elif r.remaining < r.changes:
                state = f"partly undone ({r.remaining} left)"
            else:
                state = "active"
            typer.echo(f"{r.run_id}  {r.started}  {r.changes:>5} messages  {state}")
        return
    if run and all_runs:
        typer.echo("Use either --run or --all, not both.", err=True)
        raise typer.Exit(code=1)

    changes = audit.active_changes(entries)
    if run:
        if not any(r.run_id == run for r in summaries):
            typer.echo(f"No run {run}. See: gmail-organizer undo --list", err=True)
            raise typer.Exit(code=1)
        changes = [e for e in changes if e.run_id == run]
        scope = f"run {run}"
    elif all_runs or sender:
        scope = "all runs"
    else:
        latest = next((r for r in reversed(summaries) if not r.undone), None)
        changes = [e for e in changes if latest and e.run_id == latest.run_id]
        scope = f"run {latest.run_id}" if latest else "the latest run"
    if sender:
        changes = [e for e in changes if audit.sender_matches(e.sender, sender)]
        scope += f", sender {sender}"
    if not changes:
        typer.echo(f"Nothing to undo in {scope}. See: gmail-organizer undo --list", err=True)
        raise typer.Exit(code=1)

    plan = audit.reversal_plan(changes)
    count = len({e.message_id for e in changes})
    n_runs = len({e.run_id for e in changes})
    typer.echo(f"Undo plan: {count} messages from {n_runs} run(s) ({scope}).")
    if not yes and not _confirm(f"Put the labels of {count} messages back as they were?"):
        typer.echo("Cancelled. Nothing was changed.")
        raise typer.Exit(code=1)

    client = _client(auth.MODIFY)
    try:
        live_ids = set(client.list_labels().values())
        undo_id = audit.new_run_id()
        for (add, remove), group in plan.items():
            # A label the user deleted since cannot be removed (and is already gone).
            client.batch_modify(
                sorted({e.message_id for e in group}),
                add=[a for a in add if a in live_ids],
                remove=[r for r in remove if r in live_ids],
            )
            audit.write(
                [
                    audit.Entry(
                        undo_id,
                        "undo",
                        message_id=e.message_id,
                        sender=e.sender,
                        labels_before=list(remove),
                        labels_after=list(add),
                        undoes=e.run_id,
                    )
                    for e in group
                ]
            )
    except GmailError as exc:
        _fail(exc)
    typer.secho(f"Reversed {count} messages ({scope}).", fg=typer.colors.GREEN, bold=True)


CLAUDE_NOTICE = """\
You chose Claude, a cloud AI from Anthropic. For each sender the rules could not place, this sends
Anthropic the redacted sender and up to five redacted subjects (never the email body), as shown by
`gmail-organizer suggest --preview`. It needs an Anthropic API account (separate from a claude.ai
chat plan) and costs about 1-2 US cents per 1,000 senders. For a free option that keeps everything
on this computer, use --provider ollama instead."""


@app.command()
def suggest(
    provider: str | None = typer.Option(
        None,
        "--provider",
        "-p",
        help="ollama (local, free) or claude (cloud). Default: rules file.",
    ),
    model: str | None = typer.Option(None, "--model", help="Model name, if not the default."),
    preview: bool = typer.Option(
        False, "--preview", help="Only print exactly what would be sent to the AI. Sends nothing."
    ),
    redo: bool = typer.Option(False, "--redo", help="Ask again for senders already suggested."),
    clear: bool = typer.Option(False, "--clear", help="Forget all saved AI suggestions and exit."),
    max_senders: int | None = typer.Option(
        None, "--max", min=1, help="Ask about at most this many senders."
    ),
    rules_file: Path | None = typer.Option(None, "--rules", help="Rules file to use."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the one-time Claude opt-in prompt."),
) -> None:
    """Ask an AI to suggest labels for senders no rule matched. Changes nothing in Gmail.

    Suggestions are saved locally; `scan` shows them and `apply` uses them, asking first as usual.
    """
    if clear:
        with Cache() as cache:
            n = cache.clear_suggestions()
        typer.echo(f"Forgot {n} AI suggestions.")
        return
    ruleset, _ = _load_rules(rules_file)
    settings = ruleset.ai
    provider = provider or settings.provider
    if provider not in ("ollama", "claude"):
        typer.echo("--provider must be ollama or claude.", err=True)
        raise typer.Exit(code=1)
    model = model or settings.model if provider == settings.provider else model
    model = model or llm.DEFAULT_MODELS[provider]
    source = f"{provider} {model}"

    messages = _inbox(None, False)
    with Cache() as cache:
        known = cache.suggestions()
    plain = rules.Classifier(ruleset, rules.promotion_domains(messages))
    by_sender: dict[str, list] = {}
    people = set()
    for m in messages:
        if plain.classify(m).label is not None:
            continue
        if is_person(m.sender_email):
            people.add(m.sender_email)  # a real person: never sent to the AI, never labelled
            continue
        if redo or m.sender_email not in known:
            by_sender.setdefault(m.sender_email, []).append(m)
    senders = sorted(by_sender, key=lambda s: -len(by_sender[s]))[:max_senders]
    if people:
        typer.echo(
            f"Skipping {len(people)} senders that look like real people: their mail is not sent "
            "to the AI and is left unlabelled."
        )
    if not senders:
        typer.echo("Every other sender is already covered by a rule or a saved suggestion.")
        return

    names = sorted(guess_names(messages) - {w for w in settings.redact_words})
    words = [*settings.redact_words, *names]

    def redacted(sender: str) -> tuple[str, list[str]]:
        ms = by_sender[sender]
        subjects = list(dict.fromkeys(redact_subject(m.subject, words) for m in ms))
        return redact_sender(sender, ms[0].sender_name, words), subjects[: llm.MAX_SUBJECTS]

    if preview:
        typer.echo(f"Would ask {source} about {len(senders)} senders. Nothing is sent now.")
        if names:
            typer.echo("Also hiding names found in greetings: " + ", ".join(names))
        typer.echo("")
        for s in senders:
            who, subjects = redacted(s)
            typer.echo(f"{who}  ({len(by_sender[s])} emails)")
            for subj in subjects:
                typer.echo(f"    {subj}")
        return

    if provider == "claude":
        with Cache() as cache:
            consented = cache.get_state("claude_consent") == "yes"
        if not consented:
            typer.echo(CLAUDE_NOTICE + "\n")
            if not yes and not _confirm("Send redacted senders and subjects to Claude?"):
                typer.echo("Cancelled. Nothing was sent.")
                raise typer.Exit(code=1)
            with Cache() as cache:
                cache.set_state("claude_consent", "yes")
    try:
        ai = llm.make_provider(provider, model)
    except llm.LLMError as exc:
        _fail(exc)

    typer.echo(f"Asking {source} about {len(senders)} senders (only redacted text is sent).")
    counts: Counter[str] = Counter()
    try:
        for i, s in enumerate(senders, 1):
            who, subjects = redacted(s)
            result = ai.suggest(who, subjects)
            with Cache() as cache:
                cache.save_suggestion(s, result.label.value, result.confidence, source)
            shown = result.label.value if result.confidence == "high" else "Review (unsure)"
            counts[shown] += len(by_sender[s])
            typer.echo(f"  [{i}/{len(senders)}] {who[:44]:<44} -> {shown}")
    except llm.LLMError as exc:
        typer.echo("Suggestions so far are saved.", err=True)
        _fail(exc)
    except KeyboardInterrupt:
        typer.echo("\nStopped. Suggestions so far are saved; run suggest again to continue.")
        raise typer.Exit(code=130) from None
    typer.echo("\nEmails covered by the new suggestions:")
    for name, n in counts.most_common():
        typer.echo(f"  {_paint(name)} {n}")
    if isinstance(ai, llm.ClaudeProvider):
        typer.echo(f"Claude usage: about ${ai.cost_usd():.4f}.")
    typer.echo("Nothing changed in Gmail. Next: gmail-organizer scan, then gmail-organizer apply")


@app.command()
def review() -> None:
    """Weekly report of unknown senders, with suggested actions to confirm."""
    _not_yet(7)


if __name__ == "__main__":
    app()

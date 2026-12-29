"""Command line entry point. Commands not built yet exit 1 and say which build step adds them."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import typer

from gmail_organizer import __version__, audit, auth, paths, rules
from gmail_organizer.cache import Cache
from gmail_organizer.gmail import GmailClient, GmailError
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
    classifier = rules.Classifier(ruleset, rules.promotion_domains(messages))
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
        typer.echo(f"{name:<26} {m.sender_email[:30]:<30} {m.subject[:50]:<50}  [{d.reason}]")
    typer.echo("\nSummary:")
    for name, n in counts.most_common():
        typer.echo(f"  {name:<26} {n}")
    if counts["(unclassified)"] and not show_all:
        typer.echo("Unclassified messages are hidden; pass --all to list them.")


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
    classifier = rules.Classifier(ruleset, rules.promotion_domains(messages))
    try:
        existing = client.list_labels()
    except GmailError as exc:
        _fail(exc)

    plan: dict[rules.Label, list[tuple]] = {}
    for m in messages:
        d = classifier.classify(m)
        if d.label is None or (only and d.label not in only):
            continue
        if sender and not audit.sender_matches(m.sender_email, sender):
            continue
        if existing.get(d.label.gmail_name) in m.label_ids:
            continue  # already labelled
        plan.setdefault(d.label, []).append((m, d))

    if not plan:
        typer.echo("Nothing to do: every matched message already has its label.")
        return
    total = sum(len(v) for v in plan.values())
    to_create = sorted(
        {n for n in [rules.PARENT_LABEL, *(lab.gmail_name for lab in plan)] if n not in existing}
    )
    typer.echo(
        f"Checked {len(messages)} messages. Plan (labels are only added; nothing moved or deleted):"
    )
    for label, items in sorted(plan.items(), key=lambda kv: -len(kv[1])):
        typer.echo(f"  {label.gmail_name:<26} {len(items)}")
    if to_create:
        typer.echo("New labels to create: " + ", ".join(to_create))
    if not yes and not _confirm(f"Add labels to {total} messages?"):
        typer.echo("Cancelled. Nothing was changed.")
        raise typer.Exit(code=1)

    run_id = audit.new_run_id()
    done = 0
    try:
        ids = client.ensure_labels([lab.gmail_name for lab in plan])
        for name in to_create:
            audit.write([audit.Entry(run_id, "create_label", reason=name)])
        for label, items in plan.items():
            label_id = ids[label.gmail_name]
            client.batch_modify([m.id for m, _ in items], add=[label_id])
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
                        labels_after=[*m.label_ids, label_id],
                        label_names={label_id: label.gmail_name},
                    )
                    for m, d in items
                ]
            )
            done += len(items)
    except GmailError as exc:
        typer.echo(f"Stopped after {done} of {total} messages (run {run_id}).", err=True)
        _fail(exc)
    typer.echo(f"Labelled {done} messages. Run id {run_id}. To reverse: gmail-organizer undo")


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
    if not yes and not _confirm(f"Remove the labels added to {count} messages?"):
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
    typer.echo(f"Reversed {count} messages ({scope}).")


@app.command()
def review() -> None:
    """Weekly report of unknown senders, with suggested actions to confirm."""
    _not_yet(7)


if __name__ == "__main__":
    app()

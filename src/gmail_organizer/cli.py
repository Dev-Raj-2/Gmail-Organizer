"""Command line entry point. Commands not built yet exit 1 and say which build step adds them."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import typer

from gmail_organizer import __version__, auth, paths, rules
from gmail_organizer.gmail import GmailClient, GmailError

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


def _client() -> GmailClient:
    try:
        creds = auth.load_credentials(auth.READ)
    except auth.AuthError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    return GmailClient.from_credentials(creds)


def _fetch(limit: int):
    try:
        return _client().recent(limit)
    except GmailError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc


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
    limit: int = typer.Option(100, "--limit", "-n", min=1, max=2000, help="How many messages."),
    rules_file: Path | None = typer.Option(None, "--rules", help="Rules file to use."),
    show_all: bool = typer.Option(False, "--all", help="Also list messages no rule matched."),
) -> None:
    """Dry run: show which label each inbox message would get. Changes nothing."""
    ruleset, source = _load_rules(rules_file)
    classifier = rules.Classifier(ruleset)
    messages = _fetch(limit)
    counts: Counter[str] = Counter()
    typer.echo(f"Dry run on {len(messages)} messages, rules from {source}. Nothing is changed.\n")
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


@app.command()
def apply() -> None:
    """Apply the labels a scan proposes, writing every change to the audit log."""
    _not_yet(4)


@app.command()
def undo() -> None:
    """Reverse changes recorded in the audit log."""
    _not_yet(4)


@app.command()
def review() -> None:
    """Weekly report of unknown senders, with suggested actions to confirm."""
    _not_yet(7)


if __name__ == "__main__":
    app()

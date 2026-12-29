# gmail-organizer

Local-first, metadata-only Gmail organizer CLI (Python). Requirements live in
`../Gmail-Organizer-Brief.md`; session status and open items in `../gmail-organizer-handoff.md`
(private, outside the repo). Read both at the start of a session.

## Non-negotiables
- Never request message bodies: no `format="full"`/`"raw"`, no attachments endpoint.
  `tests/test_no_body_access.py` enforces this.
- Never permanently delete. Trash only through rules or user confirmation, never because of an LLM.
- Dry run by default; every applied change goes to the audit log with labels before and after.
- Secrets, token, audit log and cache live in `paths.config_dir()` (`~/.config/gmail-organizer/`), written with `paths.write_private` (0600).
- Trusted labels (Banking, Investments) require SPF/DKIM pass.
- The LLM sees only redacted sender and subject, and returns one label from a fixed enum.
- Spaces, not tabs.

## Dev loop
`.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest`

## Commits
End every commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
Don't push or create the GitHub repo unless asked.

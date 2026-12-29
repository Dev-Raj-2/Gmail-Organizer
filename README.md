# gmail-organizer

A local-first command line tool that sorts your Gmail into labels (Banking, Investments, Shopping,
Travel, ...). It reads **metadata only** (sender, subject, date, attachment flag), runs **dry by
default**, and **never deletes** anything.

> Status: early development (build step 1 of 9). Not usable yet.

## What it can and cannot see

| | |
|---|---|
| Sender, subject, date, labels, attachment flag | Yes |
| Authentication results (SPF/DKIM), List-Unsubscribe header | Yes |
| Message bodies and attachments | **No.** The code never requests them, and a test enforces it |
| Permanently delete mail | **No.** Not possible with the scope used |

Permissions come in two steps:

- `gmail-organizer setup` asks only for `gmail.metadata`. Google itself refuses to return message
  bodies to this scope, so `list` and `scan` cannot see your mail's content even in theory.
- `gmail-organizer setup --modify` asks for `gmail.modify`, the smallest scope that can apply
  labels, and is needed only by `apply` and `undo`. That scope *technically* allows reading
  bodies, so the promise is kept in code (`tests/test_no_body_access.py` fails the build if
  anything requests a body, an attachment, or a permanent delete).

## Usage

```bash
gmail-organizer setup            # sign in, read-only
gmail-organizer list             # newest 20: date, sender, subject
gmail-organizer init-rules       # copy the default rules to your config folder to edit
gmail-organizer scan --all       # dry run: which label each message would get
gmail-organizer scan --full      # same, but re-read the whole inbox instead of the cache
gmail-organizer setup --modify   # allow label changes (once)
gmail-organizer apply --sender airtel.com   # try a small batch first; asks before changing
gmail-organizer apply            # label everything scan matched
gmail-organizer undo --list      # every apply run, from the audit log
gmail-organizer undo             # reverse the latest run exactly
gmail-organizer undo --sender airtel.com   # reverse one sender's labels, across runs
gmail-organizer undo --all       # reverse everything not yet undone
```

`apply` only *adds* labels under `Organizer/`. It never archives, moves, trashes or deletes.

The first `scan` or `apply` reads the whole inbox (about 40 messages a second) and keeps the
metadata in a local cache. Later runs ask Gmail only what changed since, so they take seconds.
Gmail keeps about a week of change history; after a longer gap the tool simply reads everything
again. Delete `cache.db` (see `gmail-organizer where`) at any time.

## Where your data lives

Your OAuth credentials, token, audit log and cache stay on your machine, in
`~/.config/gmail-organizer/` (owner-only permissions), never in this folder. Run
`gmail-organizer where` to see the exact paths. Nothing is sent anywhere except Google's Gmail
API and, only if you opt in, the LLM provider you choose (subjects are redacted first).

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install   # gitleaks + ruff on every commit (pip install pre-commit)
ruff check . && ruff format --check . && pytest
```

## Roadmap

1. Project scaffold, CI, secret scanning (**done**)
2. OAuth setup and listing recent subjects (**done**)
3. Rules engine with SPF/DKIM trust gate, dry-run `scan` (**done**)
4. `apply`, audit log, `undo` (**done**)
5. Local cache and incremental sync (**done**)
6. Optional LLM fallback (Claude Haiku or a local Ollama model)
7. Weekly review report, safe unsubscribe
8. Setup guide for non-developers, first release
9. Export rules as native Gmail filters

## License

MIT

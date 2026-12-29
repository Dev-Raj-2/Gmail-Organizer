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

The tool asks for the `gmail.modify` scope, the smallest one that allows applying labels. That
scope *technically* allows reading bodies; this project keeps the promise in code instead
(`tests/test_no_body_access.py` fails the build if anything requests a body).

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
2. OAuth setup and listing recent subjects
3. Rules engine with SPF/DKIM trust gate, dry-run `scan`
4. `apply`, audit log, `undo`
5. Sender cache and incremental sync
6. Optional LLM fallback (Claude Haiku or a local Ollama model)
7. Weekly review report, safe unsubscribe
8. Setup guide for non-developers, first release
9. Export rules as native Gmail filters

## License

MIT

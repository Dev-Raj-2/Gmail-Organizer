# Security policy

This tool holds an OAuth token for your mailbox, so security reports are taken seriously.

## Reporting

Please report vulnerabilities privately through GitHub's "Report a vulnerability" button on the
Security tab of this repository. Do not open a public issue.

## Design guarantees

- Metadata only: message bodies and attachments are never requested (enforced by a test).
- No permanent deletion: the requested scope cannot permanently delete mail.
- Dry run by default; every applied change is written to a local audit log and can be undone.
- Secrets live in `~/.config/gmail-organizer/` with owner-only permissions, never in the repo.
- An LLM, if enabled, sees only redacted sender and subject text, returns one label from a fixed
  list, and cannot trigger any destructive action.
- Trusted labels (Banking, Investments) require the sender to pass SPF or DKIM.

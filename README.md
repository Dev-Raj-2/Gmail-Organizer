<p align="center">
  <img src="https://raw.githubusercontent.com/Dev-Raj-2/Gmail-Organizer/main/docs/assets/banner.svg" alt="Gmail-Organizer: sort your Gmail into tidy labels, privately, on your own computer" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Dev-Raj-2/Gmail-Organizer/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Dev-Raj-2/Gmail-Organizer/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://pypi.org/project/gmail-organizer/"><img alt="PyPI" src="https://img.shields.io/pypi/v/gmail-organizer?color=89b4fa&label=pypi"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-89b4fa?logo=python&logoColor=white">
  <img alt="Windows, macOS, Linux" src="https://img.shields.io/badge/runs%20on-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-cba6f7">
  <img alt="Reads headers only" src="https://img.shields.io/badge/reads-headers%20only-a6e3a1">
  <img alt="Never deletes" src="https://img.shields.io/badge/deletes-never-f38ba8">
  <a href="https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-f9e2af"></a>
</p>

<p align="center">
  <a href="#-get-started"><b>Get started</b></a> ·
  <a href="https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/docs/setup.md"><b>Setup guide</b></a> ·
  <a href="#-the-labels"><b>Labels</b></a> ·
  <a href="#-optional-ai-for-what-the-rules-miss"><b>Optional AI</b></a> ·
  <a href="#-how-it-compares"><b>How it compares</b></a>
</p>

---

**Your inbox, sorted into labels like Banking, Payments and Bills, Shopping, Travel and Jobs, and
nobody else gets your email.** Gmail-Organizer runs on your own computer. It looks only at who sent
each email and its subject line, shows you the plan before it changes anything, and never deletes a
thing.

<p align="center">
  <img src="https://raw.githubusercontent.com/Dev-Raj-2/Gmail-Organizer/main/docs/demo.gif" alt="Gmail-Organizer sorting a sample inbox: preview, apply, undo" width="100%">
  <br><sub><i>Preview → apply → undo, on a made-up inbox. Nothing here touched a real mailbox.</i></sub>
</p>

> [!NOTE]
> Early days: it works, and it's tested on Windows, macOS and Linux, but expect changes before 1.0.

## ✨ Why use it

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🔐 Private by design</h3>
      Reads senders and subjects, never the text of your emails. It talks to Google straight from
      your computer: no company server, no account, no tracking.
    </td>
    <td width="50%" valign="top">
      <h3>🧯 Safe to try</h3>
      Every run is a preview until you say <b>yes</b>. It only touches its own <i>Organizer</i>
      labels, never archives or deletes, and <code>undo</code> puts every label back exactly.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>🕵️ Hard to fool</h3>
      Banking, investment and government labels need Gmail to confirm the sender is genuine
      (SPF/DKIM). A fake <i>"Your KYC is pending"</i> lands in <b>Review</b>, not <b>Banking</b>.
    </td>
    <td valign="top">
      <h3>🇮🇳 Knows Indian inboxes</h3>
      Banks, UPI and payment apps, telecom and power bills, food delivery, couriers, travel and job
      sites are built in. It works just as well anywhere else.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>💸 Free</h3>
      Built-in rules, written in plain English, do most of the work. An optional AI handles the rest:
      free on your own computer, or about 1-2 US cents per 1,000 senders with Claude.
    </td>
    <td valign="top">
      <h3>🧾 Everything on record</h3>
      Every change is written to a local log with the labels before and after, so you can always see
      what happened and reverse any run.
    </td>
  </tr>
</table>

## 🧭 How it works

<p align="center">
  <img src="https://raw.githubusercontent.com/Dev-Raj-2/Gmail-Organizer/main/docs/assets/how-it-works.svg" alt="How it works: sender and subject go through the rules; bank, tax and investment matches need Gmail to confirm the sender or they go to Review; unknown senders can go to the optional AI; you preview every label, it is applied only when you say yes, and undo puts it all back" width="100%">
</p>

## 🚀 Get started

> [!TIP]
> **New to this?** Install it, then run `gmail-organizer setup`: it walks you through the Google
> Cloud part page by page and puts the key file in place for you. The
> **[step-by-step setup guide](https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/docs/setup.md)**
> covers installing Python on Windows, Mac and Linux, and every Google Cloud click. About 15
> minutes, once.

<details>
<summary><b>Short version, if you've done this kind of thing before</b></summary>
<br>

1. Install Python 3.11+ and [pipx](https://pipx.pypa.io).
2. Install the tool:
   ```bash
   pipx install gmail-organizer
   ```
3. Run `gmail-organizer setup`. If you've already made a **Desktop app** OAuth client (Gmail API
   enabled, External consent screen, you as a test user), it picks up the `client_secret_*.json`
   from Downloads, or use `--key-file`. If not, it walks you through making one.
4. Run `gmail-organizer scan`.

</details>

## ⌨️ Everyday commands

| | Command | What it does |
|:-:|---|---|
| 👀 | `gmail-organizer scan` | Preview which label each email would get. Changes nothing. |
| 🏷️ | `gmail-organizer apply` | Shows the plan, asks, then adds the labels. |
| 🎯 | `gmail-organizer apply --sender airtel.com` | The same, for one sender: a good first try. |
| ↩️ | `gmail-organizer undo` | Reverses the last `apply` exactly. |
| ⏪ | `gmail-organizer undo --all` | Reverses everything the tool has ever done. |
| 📜 | `gmail-organizer undo --list` | Lists every run, and which ones are undone. |
| 🤖 | `gmail-organizer suggest` | Asks the optional AI about senders the rules don't know. |
| ✏️ | `gmail-organizer init-rules` | Copies the rules to your folder so you can edit them. |
| 📁 | `gmail-organizer where` | Shows where your settings, sign-in and logs are kept. |

`apply` needs one extra permission the first time: run `gmail-organizer setup --modify`.

## 🏷️ The labels

Labels appear in Gmail under **Organizer**, and each email gets at most one.

| | Label | What goes there |
|:-:|---|---|
| 🏦 | **Banking** 🔒 | Bank alerts, statements, cards |
| 📈 | **Investments** 🔒 | Brokers, mutual funds, depositories |
| 🏛️ | **Government and Tax** 🔒 | gov.in, income tax, PAN, EPFO, tax filing |
| 💳 | **Payments and Bills** ✔️ | Receipts, invoices, bills, refunds, UPI and payment apps, phone and power bills |
| 🛡️ | **Insurance** ✔️ | Policies, premiums, claims |
| 🔑 | **Accounts and Security** ✔️ | Login codes, sign-in alerts, password and verification emails, terms updates |
| 🍱 | **Orders and Food** | Food delivery, groceries |
| 🛍️ | **Shopping** | Orders, deliveries, couriers, review requests |
| ✈️ | **Travel** | Flights, trains, buses, cabs, hotels |
| 💼 | **Jobs** | Job sites, recruiters, applications |
| 🩺 | **Health** | Doctors, labs, pharmacies, fitness |
| 🎓 | **Education** | Courses, colleges, exams |
| 📅 | **Events** | Webinars, workshops, tickets, calendar invitations |
| 🛠️ | **Work Tools** | GitHub, Slack, Jira, Notion and similar |
| 🔁 | **Subscriptions** | Plans, memberships, free trials, renewals |
| 📰 | **Newsletters** | Substack, beehiiv and other newsletters |
| 👥 | **Social** | Social networks |
| 📣 | **Promotions** | Marketing and sales |
| ⚠️ | **Review** | Looks like a 🔒 or ✔️ label, but the sender couldn't be confirmed. Check these. |

> [!IMPORTANT]
> 🔒 **Trusted** labels come only from senders on the built-in list, and only when Gmail confirms
> the sender is genuine.<br>
> ✔️ **Checked** labels can be picked by words in the subject, but Gmail must still confirm the
> sender, and it must not be a personal address such as `@gmail.com`.

When your rules change, `apply` moves an email from its old label to the new one, and `undo` moves
it back. If you set an Organizer label yourself in Gmail, the tool leaves that email alone.

## 🔍 What it can and cannot see

| | Can it? |
|---|:-:|
| Sender, subject, date, labels, whether there's an attachment | ✅ |
| Gmail's sender checks (SPF/DKIM), the unsubscribe header | ✅ |
| The text of your emails, or attachments | ❌ The code never asks, and a test checks that |
| Permanently delete mail | ❌ The permission it uses can't, and the code never tries |

It asks Google for permission in two steps:

- **`gmail-organizer setup`** asks only for **metadata** access. With it, Google itself refuses to
  hand over email text, so `scan` couldn't read your mail even if it tried.
- **`gmail-organizer setup --modify`** asks for **modify** access, the smallest permission that can
  add labels, used only by `apply` and `undo`. That permission could technically read email text,
  so here the promise is kept by the code: [`tests/test_no_body_access.py`](https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/tests/test_no_body_access.py)
  fails the build if anything asks for a body, an attachment or a permanent delete.

## 🤖 Optional AI for what the rules miss

**You don't need it:** the rules sort most mail on their own (about 90% of a typical inbox in
testing). For the senders they don't know, `gmail-organizer suggest` asks an AI for one label per
sender.

- The AI sees only the sender and up to five subject lines, with names, numbers, amounts, links and
  addresses masked first. Mail from real people is never sent.
- It picks from a fixed list and **can't** choose Banking, Investments or Government and Tax.
- Nothing changes in Gmail until you run `apply`.

| | Provider | Cost | Where your data goes |
|:-:|---|---|---|
| 🦙 | **[Ollama](https://ollama.com/download)** (default) | Free | Nowhere: it runs on your computer. `ollama pull qwen2.5:7b` (4.7 GB), or `llama3.2:3b` (2 GB) under 12 GB of memory. `suggest` picks the right one for your computer |
| ☁️ | **Claude Haiku** (`--provider claude`) | ~1-2 US cents per 1,000 senders | Anthropic, masked, after you agree. Needs an API account from the [Claude Console](https://platform.claude.com); a claude.ai chat plan doesn't include API access |

`gmail-organizer suggest --preview` shows exactly what would be sent, and sends nothing. More in
the [setup guide, step 5](https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/docs/setup.md#5-optional-the-free-local-ai-ollama).

## ✏️ Your own rules

`gmail-organizer init-rules` copies the rules to `rules.yaml` in your settings folder. Rules are
checked from top to bottom and the first match wins, so put yours at the top:

```yaml
rules:
  - label: Jobs
    domains: [mycompany-careers.com]
  - label: Payments and Bills
    senders: [accounts@mylandlord.in]
  - label: Shopping
    subject_any: ["order * confirmed"]   # * means "up to three words"
```

The comments in [`default_rules.yaml`](https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/src/gmail_organizer/default_rules.yaml) explain every option
and the order the built-in rules follow.

## 📁 Where your data lives

Everything stays on your computer, in one folder only your user account can read:

| | |
|---|---|
| 🍎 🐧 Mac and Linux | `~/.config/gmail-organizer/` |
| 🪟 Windows | `C:\Users\<you>\.config\gmail-organizer\` |
| 🔑 Your sign-in | The system password store (macOS Keychain, Windows Credential Manager) when available |

The folder holds your Google key file, the log of every change, and a cache that makes later runs
take seconds. Nothing leaves your computer except requests to Google's Gmail service and, only if
you choose it, masked subjects sent to the AI provider you pick.

## ⚖️ How it compares

There's a lot of good work in this space. Here's where Gmail-Organizer fits, based on each
project's public docs as of December 2026:

| | Runs on your computer | Never reads email text | Sorts mail already in your inbox | Checks bank senders are genuine | Price |
|---|:-:|:-:|:-:|:-:|---|
| **Gmail-Organizer** | ✅ | ✅ | ✅ | ✅ | Free |
| [gmailctl](https://github.com/mbrt/gmailctl) | ✅ | ✅ | ❌ new mail only | ❌ | Free |
| [Inbox Zero](https://github.com/elie222/inbox-zero) | Self-host (Next.js, Postgres, Redis) or hosted | ❌ | ✅ | ❌ | Free self-hosted, $20–50 a month hosted |
| Hosted cleaners (SaneBox, Clean Email…) | ❌ | Varies | ✅ | ❌ | Subscription |

> [!TIP]
> **gmailctl and Gmail-Organizer go well together.** gmailctl manages Gmail's own filters for
> mail that hasn't arrived yet; Gmail-Organizer tidies the mail you already have. Exporting rules
> as gmailctl filters is on the roadmap.

## 🛠️ Development

```bash
git clone https://github.com/Dev-Raj-2/Gmail-Organizer && cd Gmail-Organizer
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pre-commit install                 # gitleaks + ruff on every commit
ruff check . && ruff format --check . && pytest
```

The demo GIF is recorded with [VHS](https://github.com/charmbracelet/vhs): `vhs docs/demo/demo.tape`.
It runs the real CLI against a made-up mailbox ([`docs/demo/demo.py`](https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/docs/demo/demo.py)) and
never contacts Google.

## 🗺️ Roadmap

- [x] Project scaffold, CI on Windows, macOS and Linux, secret scanning
- [x] Google sign-in with metadata-only access
- [x] Rules engine with sender verification and a dry-run `scan`
- [x] `apply`, audit log and `undo`
- [x] Local cache and fast incremental sync
- [x] Optional AI (Ollama or Claude Haiku)
- [x] Setup guide for non-developers
- [x] First release on PyPI (0.1.0), guided setup (0.2.0)
- [ ] Weekly review report and safe unsubscribe
- [ ] Export rules as native Gmail filters (gmailctl)

## 🙏 Thanks

- [VHS](https://github.com/charmbracelet/vhs) by Charm records the demo, using the
  [Catppuccin](https://github.com/catppuccin/catppuccin) Mocha colours that this README borrows too.
- [gmailctl](https://github.com/mbrt/gmailctl) showed how pleasant Gmail rules-as-code can be.
- [lieer](https://github.com/gauteh/lieer) draws the same line: change labels, never the messages.
- [afew](https://github.com/afewmail/afew) was the first tool I found that sorts mail by its DKIM
  result.

## 📄 Licence

[MIT](https://github.com/Dev-Raj-2/Gmail-Organizer/blob/main/LICENSE). Use it, change it, share it.

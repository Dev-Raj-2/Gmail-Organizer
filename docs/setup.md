# Setup guide

This guide takes you from nothing to a sorted inbox. You don't need to be a programmer: you copy
commands into a terminal and click through a few Google pages. Plan on about 20 minutes, once.

**What you'll do**

1. [Install Python](#1-install-python) (the language the tool is written in)
2. [Install Gmail-Organizer](#2-install-gmail-organizer)
3. [Create your own Google Cloud project](#3-create-your-google-cloud-project) so the tool can
   reach your Gmail. It belongs to you, so no company sits between you and your mail.
4. [Sign in and try it](#4-sign-in-and-try-it)
5. [Optional: add the free local AI](#5-optional-the-free-local-ai-ollama)

> **Opening a terminal**
> - **Windows:** press the Windows key, type `PowerShell`, press Enter.
> - **Mac:** press Cmd + Space, type `Terminal`, press Enter.
> - **Linux:** press Ctrl + Alt + T, or find "Terminal" in your apps.
>
> In this guide, copy each grey box into the terminal and press Enter.

---

## 1. Install Python

You need Python 3.11 or newer. Check first; you may already have it:

| Windows | Mac and Linux |
|---|---|
| `py --version` | `python3 --version` |

If you see `Python 3.11` or higher, skip to step 2. Otherwise:

- **Windows:** install "Python 3.13" from the **Microsoft Store**, or download it from
  [python.org/downloads](https://www.python.org/downloads/). If you use the python.org installer,
  tick **"Add python.exe to PATH"** on its first screen. Then close and reopen PowerShell.
- **Mac:** download the installer from [python.org/downloads](https://www.python.org/downloads/),
  or with [Homebrew](https://brew.sh): `brew install python`
- **Linux (Ubuntu, Debian):** `sudo apt install python3 python3-venv pipx`

## 2. Install Gmail-Organizer

We use **pipx**, which installs command-line tools in their own private space so they never
interfere with anything else on your computer.

**Windows** (PowerShell):

```powershell
py -m pip install --user pipx
py -m pipx ensurepath
```

Close and reopen PowerShell, then:

```powershell
pipx install gmail-organizer
```

**Mac and Linux:**

```bash
python3 -m pip install --user pipx    # Mac with Homebrew: brew install pipx
python3 -m pipx ensurepath
```

Close and reopen the terminal, then:

```bash
pipx install gmail-organizer
```

Check it worked: `gmail-organizer version`

To update later: `pipx upgrade gmail-organizer`. To try the newest, unreleased code instead: `pipx install --force https://github.com/Dev-Raj-2/Gmail-Organizer/archive/refs/heads/main.zip`.

## 3. Create your Google Cloud project

Gmail only lets apps in that the mailbox owner has approved. Instead of trusting a company's app,
you create a tiny private "app" of your own in Google Cloud. It's free, needs no credit card, and
only you can use it.

> **Tip: use the right Google account.** If you're signed in to several Google accounts, Google
> Cloud often jumps back to the wrong one. Open a private or incognito window, or a separate
> browser profile, and sign in **only** with the Gmail address you want to organise.

### 3a. Create the project

1. Go to [console.cloud.google.com](https://console.cloud.google.com) and sign in.
   If asked, accept the terms. You do **not** need to start a free trial.
2. At the top left, click the project picker (it may say "Select a project"), then
   **New project**.
3. Name it `gmail-organizer`, leave Location as is, click **Create**.
4. Make sure the new project is selected in the project picker before you go on.

### 3b. Turn on the Gmail API

1. Open [APIs & Services → Library](https://console.cloud.google.com/apis/library).
2. Search for **Gmail API**, click it, click **Enable**.

### 3c. Describe your app (the consent screen)

1. Open [Google Auth Platform](https://console.cloud.google.com/auth/overview) and click
   **Get started**.
2. **App information:** App name `Gmail-Organizer`, User support email: your Gmail. **Next**.
3. **Audience:** choose **External**. **Next**.
4. **Contact information:** your Gmail again. **Next**.
5. Tick the agreement, click **Continue**, then **Create**.

### 3d. Allow yourself in

New apps start in **Testing**, where only people on a list can sign in.

1. In Google Auth Platform, open **Audience**.
2. Under **Test users**, click **Add users**, type your Gmail address, click **Save**.

> In Testing, Google asks you to sign in again every 7 days. When that happens, the tool tells you
> to run `gmail-organizer setup` again. That's normal and takes a few seconds.

### 3e. Create the key file

1. In Google Auth Platform, open **Clients** and click **Create client**.
2. **Application type:** choose **Desktop app**. Name: `gmail-organizer`. Click **Create**.
3. In the box that appears, click **Download JSON**. A file named like
   `client_secret_1234....json` lands in your Downloads folder.
4. Find your config folder:

   ```
   gmail-organizer where
   ```

5. Move the downloaded file into that folder and rename it to **`credentials.json`**:

   **Windows** (PowerShell):

   ```powershell
   mkdir "$HOME\.config\gmail-organizer" -Force
   move "$HOME\Downloads\client_secret_*.json" "$HOME\.config\gmail-organizer\credentials.json"
   ```

   **Mac and Linux:**

   ```bash
   mkdir -p ~/.config/gmail-organizer
   mv ~/Downloads/client_secret_*.json ~/.config/gmail-organizer/credentials.json
   chmod 600 ~/.config/gmail-organizer/credentials.json
   ```

This file identifies *your* app to Google. Keep it private: don't email it, and don't put it in
a shared folder or on GitHub.

## 4. Sign in and try it

```
gmail-organizer setup
```

A browser window opens. Sign in with your Gmail. You'll see a warning: **"Google hasn't verified
this app."** That's expected, because the app is the one you just made. Click **Continue**, then
allow the permission. The first sign-in is **read-only**: the tool can see senders and subjects,
and Google refuses to give it your email text.

Now see what it would do. This changes nothing:

```
gmail-organizer scan
```

Happy with it? Allow label changes (one more sign-in), then apply:

```
gmail-organizer setup --modify
gmail-organizer apply --sender airtel.com    # try one sender first
gmail-organizer apply                        # then everything
```

`apply` always shows the plan and asks first. If you don't like the result:

```
gmail-organizer undo
```

Labels appear in Gmail's left sidebar under **Organizer**. Nothing is moved out of your inbox,
archived or deleted.

## 5. Optional: the free local AI (Ollama)

Rules sort most mail. For the senders they don't know, an AI can suggest a label. Ollama runs the
AI on your own computer, so nothing leaves it, and it's free.

1. Download and install Ollama from [ollama.com/download](https://ollama.com/download)
   (Windows, Mac and Linux). On Windows and Mac it starts by itself in the background.
   On Linux, if it isn't running, start it with `ollama serve`.
2. Download the AI model (once, about 4.7 GB):

   ```
   ollama pull qwen2.5:7b
   ```

   Computer with less than 8 GB of memory? Use the smaller model instead:
   `ollama pull llama3.2:3b`, and add `--model llama3.2:3b` to the `suggest` commands below.
3. See exactly what would be shown to the AI (sends nothing):

   ```
   gmail-organizer suggest --preview
   ```

4. Ask for suggestions, then check and apply them as usual:

   ```
   gmail-organizer suggest
   gmail-organizer scan
   gmail-organizer apply
   ```

A graphics card makes the AI faster, but it works without one.

**Prefer a cloud AI?** `gmail-organizer suggest --provider claude` uses Claude Haiku. It needs an
Anthropic API account from the [Claude Console](https://platform.claude.com), which is separate
from a claude.ai chat plan (free or paid claude.ai plans don't include it). It costs about 1-2 US
cents per 1,000 senders. Install the extra part with
`pipx inject gmail-organizer anthropic`, sign in with `ant auth login` or set
`ANTHROPIC_API_KEY`, and the tool asks for your consent before anything is sent.

---

## Troubleshooting

| You see | Do this |
|---|---|
| `'gmail-organizer' is not recognized` / `command not found` | Close and reopen the terminal after `pipx ensurepath`. |
| `py` is not recognized (Windows) | Reinstall Python and tick "Add python.exe to PATH", or use the Microsoft Store version. |
| "Access blocked: Gmail-Organizer has not completed the Google verification process" | Your Gmail isn't a test user yet: do [step 3d](#3d-allow-yourself-in). |
| Google Cloud keeps sending you back to "Create project" | You're signed in to several accounts. Use an incognito window with only one. |
| `OAuth client file not found at ...` | The key file isn't in the folder `gmail-organizer where` shows, or isn't named exactly `credentials.json`. |
| `Sign-in expired or was revoked` (about once a week) | Normal in Testing mode. Run `gmail-organizer setup` again (add `--modify` if you use `apply`). |
| `Cannot reach Ollama at ...` | Start the Ollama app (Windows, Mac) or run `ollama serve` (Linux). |
| `Ollama does not have the model ...` | Run the `ollama pull` command from step 5. |
| A command asks "Continue? [y/N]" and you didn't mean it | Press Enter. The default is No, and nothing changes. |

## Removing it

1. `gmail-organizer undo --all` removes every label the tool added.
2. `pipx uninstall gmail-organizer`
3. Delete the config folder that `gmail-organizer where` shows.
4. Optionally delete the Google Cloud project, and remove the app's access at
   [myaccount.google.com/permissions](https://myaccount.google.com/permissions).

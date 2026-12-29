# Records docs/demo.gif with VHS (https://github.com/charmbracelet/vhs): `vhs docs/demo/demo.tape`
# from the repo root, with the project installed in .venv. The mailbox is made up (demo.py).

Output docs/demo.gif

Set Shell "bash"
Set FontSize 14
Set Width 1900
Set Height 880
Set Padding 24
Set Theme "Catppuccin Mocha"
Set WindowBar Colorful
Set TypingSpeed 45ms

Hide
Type `export GMAIL_ORGANIZER_HOME="$(mktemp -d)" PS1='$ '` Enter
Type `gmail-organizer() { .venv/bin/python docs/demo/demo.py "$@"; }` Enter
Type "clear" Enter
Sleep 800ms
Show

Type "# 1. Dry run: see where every email would go. Nothing changes." Sleep 600ms Enter
Type "gmail-organizer scan --all" Sleep 400ms Enter
Sleep 7s

Hide
Type "clear" Enter
Sleep 800ms
Show
Type "# 2. Apply: shows the plan and asks first. Labels only; nothing is deleted." Sleep 600ms Enter
Type "gmail-organizer apply" Sleep 400ms Enter
Sleep 3s
Type "y" Sleep 300ms Enter
Sleep 4s

Hide
Type "clear" Enter
Sleep 800ms
Show
Type "# 3. Changed your mind? Every change is logged and can be undone exactly." Sleep 600ms Enter
Type "gmail-organizer undo" Sleep 400ms Enter
Sleep 2s
Type "y" Sleep 300ms Enter
Sleep 4s
Sleep 1s

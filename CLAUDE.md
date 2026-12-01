# clam: notes for Claude

clam = Claude account management (earlier name: claude-accounts). When the user asks to install, set up, update or remove clam on this device:

1. Install or update (safe to run again):
   ```sh
   git clone https://github.com/alfandysurya/clam.git ~/.local/share/clam 2>/dev/null \
     || git -C ~/.local/share/clam pull --ff-only
   sh ~/.local/share/clam/install.sh
   ```
   If `~/.local/share/claude-accounts` exists (earlier name), update that one instead:
   ```sh
   git -C ~/.local/share/claude-accounts pull --ff-only && sh ~/.local/share/claude-accounts/install.sh
   ```
   - It refuses to replace a status line or a `claude2` file it did not make. Show the user the existing
     status line and ask before rerunning with `--force`; never pass `--force` on your own.
   - If it says `~/.local/bin` is not on PATH, add the line it prints to the user's shell profile, with consent.
2. The second login cannot be done by Claude. Tell the user to run, in a normal terminal (or with `!`):
   `claude2 auth login`, and to sign in with the second account. A private browser window avoids
   signing in with the first account by mistake.
3. Check: `clam doctor`. Every line must be OK; "logins are separate" proves it works.
4. Tell the user to restart open Claude sessions to see the status line and load the `switch-account` skill
   ("switch to work", "which account am I on?").

Windows (written for, not yet tested on a real Windows PC):
- Needs Git for Windows (Claude Code needs it anyway) and Python 3 from python.org. Run the install commands above
  in Git Bash. Install writes `claude2`, `clam` launchers (plus `.cmd` for Command Prompt and PowerShell) into
  `%USERPROFILE%\.local\bin`, and copies the skills; if it prints a PowerShell line for PATH, run it with consent.
- Then `claude2 auth login`, `clam doctor`. If "logins are separate" fails, the second login does not work on
  Windows: say so, do not work around it. Run both test files; fix Windows-only failures in this repo.
- Not on Windows: the menu bar app. Moving chats needs Claude Code background sessions on Windows; check with
  `clam list` first.

Chat memory sync between devices: only when the user asks, run `clam memory sync <their private repo URL>` on
the new device. It refuses public repos; never work around that.

Remove: `clam uninstall` (logins stay; `claude2 auth logout` removes the second one).

Rules:
- Never read, print or copy login tokens (Keychain items, `.credentials.json`). The tool never needs them.
- Never use `/usage`, `/status` or the email in `claude auth status` to tell the accounts apart: both accounts
  share `~/.claude.json`, so those show one account's data for the other. Use the status line or
  `subscriptionType`.
- Memory is off after install. Run `clam memory on` or `share` only when the user asks for it.
- Tests: `python3 -I test_claude_accounts.py` and `python3 -I test_claude_memory.py`.

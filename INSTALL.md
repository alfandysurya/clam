# Install clam

The quickest way on any device: open Claude Code and say

> install https://github.com/alfandysurya/clam

Claude follows this page. To do it yourself, pick your platform below. Every block is safe to run again; running it
again also updates clam.

| Platform | Status | Menu bar app |
|---|---|---|
| macOS | used every day | yes |
| Linux | written for, not tested | no |
| Windows (Git Bash) | written for, not tested | no |

## Before you start

You need on every platform:

- [Claude Code](https://docs.claude.com/en/docs/claude-code/setup), logged in with your first (personal) account.
- git.
- Python 3.6 or newer.

## macOS

1. In Terminal, run:
   ```sh
   xcode-select --install 2>/dev/null   # git and python3, if you don't have them yet
   curl -fsSL https://raw.githubusercontent.com/alfandysurya/clam/main/install.sh | sh
   ```
2. Log in with the second (work) account. Use a private browser window, so you don't sign in with the first one by
   mistake:
   ```sh
   claude2 auth login
   ```
3. Check it. Every line must say OK:
   ```sh
   clam doctor
   ```
4. Optional, the menu bar app:
   ```sh
   clam menubar
   ```

## Linux

1. Install git and Python if you don't have them (Debian or Ubuntu: `sudo apt install git python3`). Then run:
   ```sh
   curl -fsSL https://raw.githubusercontent.com/alfandysurya/clam/main/install.sh | sh
   ```
2. `claude2 auth login`, with the second account.
3. `clam doctor`. Every line must say OK.

The second login is saved in `~/.claude-account2/.credentials.json` (folder `700`).

## Windows

1. Install [Git for Windows](https://git-scm.com/download/win) (Claude Code needs it anyway) and
   [Python 3](https://www.python.org/downloads/windows/). In the Python installer, tick **Add python.exe to PATH**.
2. Open **Git Bash** and run:
   ```sh
   curl -fsSL https://raw.githubusercontent.com/alfandysurya/clam/main/install.sh | sh
   ```
   Or from PowerShell:
   ```powershell
   & "$env:ProgramFiles\Git\bin\bash.exe" -c "curl -fsSL https://raw.githubusercontent.com/alfandysurya/clam/main/install.sh | sh"
   ```
   This writes the `claude2` and `clam` commands into `%USERPROFILE%\.local\bin`. They work in Git Bash, Command
   Prompt and PowerShell. It also copies the skills.
3. If the installer prints a PowerShell line to add that folder to PATH, run it, then open a new terminal.
4. `claude2 auth login`, with the second account.
5. `clam doctor`. Every line must say OK. If "logins are separate" fails, the second login does not work on this
   Windows PC yet: please [open an issue](https://github.com/alfandysurya/clam/issues).

Not on Windows: the menu bar app. To move chats between accounts, Claude Code background sessions must work on your
PC; check with `clam list`.

## After installing

- Restart open Claude Code chats. Then the status line shows both accounts, and you can say "switch to work" or "which
  account am I on?".
- Optional, chats from your other devices: `clam memory sync <your private repo URL>`. Use the same private repo on
  every device. Public repos are refused.
- Update later: run the same install line again.
- Remove: `clam uninstall`. Your logins and chats stay; `claude2 auth logout` removes the second login.

To read the installer before you run it, clone first:

```sh
git clone https://github.com/alfandysurya/clam.git ~/.local/share/clam
less ~/.local/share/clam/install.sh
sh ~/.local/share/clam/install.sh
```

## For Claude: installing for the user

- Run the install line for the user's platform. If `~/.local/share/claude-accounts` exists (the earlier name),
  `install.sh` updates that folder instead.
- The installer refuses to replace a status line or a `claude2` file that clam did not make. Show the user the
  existing status line and ask before you run `install.sh --force`. Never pass `--force` on your own.
- If the installer says `~/.local/bin` is not on PATH, ask the user. With their consent, add the line it prints to
  their shell profile.
- You cannot do the second login. Tell the user to run `claude2 auth login` in a normal terminal, or as
  `! claude2 auth login` in the chat.
- Then run `clam doctor`. Report every line that is not OK. Do not work around a failed "logins are separate".
- Only when the user asks: `clam menubar` (macOS) and `clam memory sync <private repo URL>`.
- On Windows or Linux, also run `python3 -I test_claude_accounts.py` and `python3 -I test_claude_memory.py` in the
  clone and report failures.
- Never read, print or copy login tokens (Keychain items, `.credentials.json`).

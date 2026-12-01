# claude-accounts

Two Claude Code accounts on one Mac, with no `/login` back and forth.

| Command | Account | Login stored in |
|---|---|---|
| `claude` | personal | Keychain item `Claude Code-credentials` |
| `claude2` | work | Keychain item `Claude Code-credentials-<hash>` |

Only the login is separate. Settings, skills, plugins, MCP servers, history and memory stay shared in `~/.claude`.
Based on the undocumented `CLAUDE_SECURESTORAGE_CONFIG_DIR` variable
([article](https://zenn.dev/tksfjt1024/articles/4c6ba677040904)); checked with Claude Code 2.1.333 (macOS: login in the Keychain; Linux: in `~/.claude-account2/.credentials.json`).

## Install on a device

Tell Claude Code: **"install github.com/alfandysurya/claude-accounts"**. It follows [CLAUDE.md](CLAUDE.md).
Or by hand:

```sh
git clone https://github.com/alfandysurya/claude-accounts.git ~/.local/share/claude-accounts
sh ~/.local/share/claude-accounts/install.sh   # links claude2 + claude-accounts into ~/.local/bin, sets the status line
claude2 auth login                             # once per device, in a normal terminal, with the second account
claude-accounts doctor                         # every line OK = the two logins are separate
```

Update: run `install.sh` again. Needs macOS or Linux, Claude Code, git and python3 3.6+ (macOS:
`xcode-select --install`). Logins are per device: run `claude2 auth login` on each one.

Install refuses to replace a status line or a `claude2` file that it did not make (`--force` replaces the status line).
`claude-accounts uninstall` removes the commands, the status line and the usage cache. Logins stay.

## Switch account

Exit Claude (`/exit` or `Ctrl+C` twice), then run `claude` or `claude2` in the terminal. Add `-c` to continue the
last chat in this folder on the other account. That sends the whole chat to the other account.
Two terminal tabs can run both accounts at once.

## Switch by prompt (skill)

Install also adds the `switch-account` skill (shared by both accounts). In any Claude session say:

| Say | Does |
|---|---|
| "switch to work" / "switch to personal" / "switch account" | opens the other account in a new terminal window, same folder, on a copy of this chat |
| "switch to work, new chat" | same, but a fresh chat |
| "switch to the account with more usage" | picks the account with the most room in its 5h and 7d windows |
| "which account am I on?" | shows `claude-accounts status` |

A running session cannot change its login, so switching always starts a new session; the old one stays until you
`/exit` it. Inside a background session the copy starts as a background session on the other account
(`claude attach <id>` opens it).

A session that started on the wrong account (for example work connectors show "not connected") can be moved from
its folder: `claude-accounts switch work --session <session id> --bg`. Moving a chat sends the whole chat to the other account. Terminal and iTerm open automatically
(macOS asks once for permission); other terminals, the desktop app and background sessions get the command to paste.
Same thing by hand: `claude-accounts switch work|personal|other|best [--new] [--print]`.

## Usage status line

```
▶ claude2 work      5h ███░░░░░░░  33% 14:30   7d ██████░░░░  60% Thu 03  live
  claude  personal  5h ███░░░░░░░  33% 16:10   7d ░░░░░░░░░░   4% Tue 08  3m ago
```

- `▶` marks the account of this session. Bars: green under 60%, yellow under 85%, red above.
- Active account: numbers from every reply (exact, no extra request). The line reruns every 30 s, so reset
  times and windows that have ended stay current.
- All open sessions on this Mac share one cache, so a reply in any tab updates every tab.
- An account with no fresh numbers for 15 min (idle account, or usage from claude.ai web or the desktop app) is
  refreshed in the background with `claude -p /usage` in an isolated config folder. The usage endpoint is rate
  limited per login, so this runs at most every 15 min per account, and waits 1 hour after a failure or 429.
- `live` means numbers from the last 2 minutes; otherwise the age is shown. `new window` means the window reset
  and no newer number exists yet. `--` means no number yet.

Built-in `/usage`, `/status` and `claude auth status` show the wrong email or numbers for one of the accounts:
they read `~/.claude.json`, which both accounts share. Use the status line, or the `subscriptionType` in
`claude auth status`.

## Edge cases handled

- Idle sessions resend old numbers on every rerun: freshness comes from the session transcript's last change,
  and numbers inside one window never go down, so an old session cannot roll them back.
- A new window replaces the old one; a session that started before the reset cannot bring old numbers back.
- Concurrent sessions: atomic writes; one probe per account at a time (lock, stale after 2 min).
- Probe failure, logout or 429: old numbers are kept and marked with their age; next try in 1 hour.
- Bad or missing input, corrupt cache file, unknown login folder: the line still renders.
- Cache files are `600` in a `700` folder and hold only percentages and reset times. No tokens are read.

## Limits

- `CLAUDE_SECURESTORAGE_CONFIG_DIR` is undocumented. After a Claude Code update, run `claude-accounts doctor`:
  it fails if both commands use the same login.
- Works only for sessions started from a terminal. The Claude desktop app uses its own login.
- Shared history: `claude2 -c` or `--resume` on a personal chat sends it to the work account, and the reverse.
- `/logout` in either account can clear the shared account record. Use `claude auth login` / `claude2 auth login`
  when a login expires.
- Usage from claude.ai web shows up within 15 min, or at the next reply in that account.

## Test

```sh
python3 -I test_claude_accounts.py -v
```

A third account: add a row to `ACCOUNTS` in `claude_accounts.py` and a wrapper in `bin/`.

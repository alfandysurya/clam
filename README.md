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

Every chat keeps the login it started with. Switching **moves** the chat to the other login: same chat, same name,
same ID. There is never a copy.

| Say in a chat | Or run | Does |
|---|---|---|
| "switch to work" / "switch to personal" | `claude-accounts switch work` | moves this chat when the reply ends |
| "switch to work and push the docs" | `... switch work --then "push the docs"` | moves it, then carries on with the request |
| "switch to the account with more usage" | `... switch best` | picks the login with the most room left |
| "move the Report chat to work" | `... switch work --session Report` | moves another background chat (ID or name) |
| "which account am I on?" | `claude-accounts status` | `▶` marks this chat's login |
| "which chats are on work?" | `claude-accounts list` | login of every background chat |
| "new chat on work" | `claude2` | fresh chat |

- **Background chats** (session list): the chat closes for a few seconds, then open the same row again. A
  notification says when it is ready. `claude attach <ID>` needs a normal terminal; `!` inside a chat cannot do it.
- **Chats in a terminal**: type `/exit`, then run the one command it prints.
- Moving a chat sends the whole chat to the other account.
- Not moved, with the reason: a chat that is busy, has a background task running, or owns a git worktree.

How: a resumed background chat always keeps its saved login, so the chat is stopped, taken off the list
(`claude rm`, which keeps the conversation), and resumed under the same ID on the other login. `claude rm` deletes
the chat's temp folder, so that is set aside first and put back. If the new login fails to start, the chat is put
back on its old one. Results are in `~/.claude/account-usage/moves.log`.

## Chat memory

Finds what happened in past chats, and can give new chats a short index of recent ones. Off until you turn it on.

| Say | Or run |
|---|---|
| "what did we decide about the voucher rules?" | `claude-accounts memory search voucher rules`, then `memory show <ID>` |
| "turn memory on" | `claude-accounts memory on`: new chats start with notes on the last 5 chats of the project |
| "share this project between accounts" | `claude-accounts memory share` |
| "forget that chat" | `claude-accounts memory forget <ID>` |

- Uses the chats Claude Code already saves and its own compaction summaries, in a local search index. No second model,
  no background service, no network, no login token. Notes add up to about 650 tokens to a new chat.
- **An account sees only chats it has run**, in the same project. A moved chat is seen by both. `share` opens one
  project to both accounts. A chat whose login is unknown is seen by neither.
- Indexed: your prompts, Claude's replies, names of edited files. Never: tool output, commands, file contents, thinking.
  `<private>...</private>` is left out and secret-looking text is masked (best effort, not a guarantee).
- Deleting a saved chat removes it from memory. The index is one `600` file, unencrypted like the chats themselves.
- The account rule is a filter in this tool, not a lock: any program run by you can read the saved chats.

Idea from [claude-mem](https://github.com/thedotmack/claude-mem) (Apache-2.0); written from scratch, no code copied.
claude-mem has more: AI-written notes, meaning-based search, a viewer, other agents, cloud sync.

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
  and numbers inside one window never go down.
- A just-moved background chat briefly reports its old login's limits. A window cannot change before it resets, so
  a different one is rejected, and so is one that belongs to the other account. The probe is authoritative and
  runs at least hourly.
- Concurrent sessions: atomic writes; one probe per account at a time (lock, stale after 2 min).
- Probe failure, logout or 429: old numbers are kept and marked with their age; next try in 1 hour.
- Bad or missing input, corrupt cache file, unknown login folder: the line still renders.
- Cache files are `600` in a `700` folder and hold only percentages and reset times. No tokens are read.

## Limits

- `CLAUDE_SECURESTORAGE_CONFIG_DIR` is undocumented. After a Claude Code update, run `claude-accounts doctor`:
  it fails if both commands use the same login.
- Works only for sessions started from a terminal. The Claude desktop app uses its own login.
- Shared history: resuming a personal chat with `claude2` sends it to the work account, and the reverse.
- `/logout` in either account can clear the shared account record. Use `claude auth login` / `claude2 auth login`
  when a login expires.
- Usage from claude.ai web shows up within 15 min, or at the next reply in that account.

## Test

```sh
python3 -I test_claude_accounts.py -v
python3 -I test_claude_memory.py -v
```

A third account: add a row to `ACCOUNTS` in `claude_accounts.py` and a wrapper in `bin/`.

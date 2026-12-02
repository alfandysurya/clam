# clam: every feature

clam (Claude account management) runs two Claude Code accounts on one computer: `claude` is personal, `claude2` is
work. This page lists everything it does, in three places: the menu bar app, the `clam` command, and what you can
say in a chat. "work" and "personal" below also accept your own names from `clam rename`.

- [Menu bar app](#menu-bar-app-macos)
- [Command line](#command-line)
- [Auto-routing](#auto-routing)
- [In a chat](#in-a-chat)
- [Status line](#status-line)
- [What clam stores](#what-clam-stores)

## Menu bar app (macOS)

Install: `clam menubar` builds `~/Applications/Clam.app` on your Mac and starts it now and at every login.
Remove: `clam menubar off`.

![Menu bar panel](menubar.png)

### Icon

| Feature | How it works |
|---|---|
| Usage at a glance | A small icon, about as wide as the battery icon. |
| What it shows | Picker in the panel: **Both accounts** (two thin bars, personal on top), **one account** (one bar), or **Numbers** (for example `48 74`). |
| Which limit | Second picker: **Higher** (default: whichever of 5-hour and weekly is closest to blocking you, per account), **5-hour**, or **Weekly**. |
| Colors | Bars: plain under 60%, orange from 60%, red from 85%. Numbers: plain, red from 85% (readable on a light menu bar). |
| Hover | The numbers per account and which limit they are. |
| Click | Opens the panel; click again or anywhere else to close it. |

### Panel

| Part | Feature | How it works |
|---|---|---|
| Header | Health | Green seal: `clam doctor` passes. Orange or red: a problem, hover for the reason. Checked when the panel opens, at most every 10 minutes. |
| Account card | Status dot | Color of that account's highest use; gray when not logged in. |
| | Name | Double-click to rename it, Enter to save, Esc to cancel (same as `clam rename`). |
| | Freshness | `live`, or how old the numbers are, or `not logged in`. |
| | New chat (speech bubble +) | Opens Terminal with `claude` or `claude2` in your home folder. |
| | Log out (door icon) | Asks first, then logs out of that account only (same as `clam logout`). Other account keeps working. |
| | Log in (person +) | Shown when not logged in. Opens Terminal with `clam login <account>` for the browser sign-in. |
| | 5h and 7d bars | Use of the 5-hour and weekly limit, percent, and reset time. Numbers are gray like the macOS Battery menu, red from 85%. They grow in each time the panel opens. |
| | Chats | Click "N chats" to open the list of background chats on that account. Up to 6 show as a list, more scroll. |
| Chat row | Copy | Click the row: copies `claude attach <ID>`; the ID turns into "Copied". |
| | Move (arrows icon) | Moves the chat to the other account after asking (same as `clam switch <account> --session <ID>`). Spinner while moving; a notification with the result or the reason it did not move. |
| Sync row | Sync chats | Indexes this Mac's chats and sends/gets notes with your other devices (same as `clam sync`). The icon spins while it runs; shows when it last synced. Gray when sync is not set up. |
| Auto move row | Automatic move | Whether `clam auto` is on, its level and limit ("at 70% weekly"), and which account has passed it ("· personal over"). Hover for the rule. |
| Bottom row | Menu bar pickers | What the icon shows, and which limit (see Icon). Remembered. |
| | Quit (power icon) | Closes the app until your next login. |

Hover over any button, bar, dot or picker for a tooltip saying what it does (bars: percent used and the full reset date).

### Notifications

| When | Says |
|---|---|
| An account reaches 85% or 95% of its 5-hour or weekly limit | "Acme: weekly limit at 87%", with the reset time. Once per threshold per window. |
| A limit that was above 85% resets | "Acme: 5-hour limit reset". |
| A move from the panel finishes | The result, or why it did not move. |

### In the background

- Refreshes every 30 seconds and when the panel opens. An idle account is refreshed like the status line does it, so
  numbers stay current with no chat open.
- Runs only `clam` commands; no network access of its own. Checks that a login exists; never reads one.

## Command line

`clam` (old name `claude-accounts`, still works). `clam --help` and `clam switch --help` print short help.

### Accounts and logins

| Command | Does |
|---|---|
| `claude` | Claude Code on personal (your default login). |
| `claude2` | Claude Code on work (its own login; settings, skills and chats are shared). |
| `clam login work` | Log in to an account, in a normal terminal (opens the browser). |
| `clam logout work` | Log out of that account only. |
| `clam rename work Acme` | Show work as "Acme" in the menu bar, status line and messages; "switch to Acme" works too. `clam rename work` goes back. Up to 20 letters, digits or spaces; not another account's name, `other` or `best`. |
| `clam command work cw` | Your own command: `cw` starts Claude on work. One per account; a new one replaces it. `clam command work` removes it, `clam command` lists them. Refuses names that already exist on your computer. `claude` and `claude2` always stay. |

### Usage and chats

| Command | Does |
|---|---|
| `clam status` | Usage of both accounts; `▶` marks the account of the chat you run it in. |
| `clam status --json` | The same, plus every background chat and sync state, as JSON (what the menu bar app reads). |
| `clam list` | Every background chat and the account it runs on. |

### Move a chat

`clam switch [work|personal|other|best] [--session ID-or-name] [--then PROMPT] [--new] [--full]`

| Option | Does |
|---|---|
| `work`, `personal`, your own name | The account to move to. |
| `other` (default) | The account the chat is not on. |
| `best` | The account with the most usage left. |
| `--session X` | Move another background chat (ID or name) instead of this one. |
| `--then "PROMPT"` | After the move, the chat carries on with PROMPT. |
| `--new` | A new chat on that account instead of a move; prints the command to run (with PROMPT as first message). |
| `--full` | Keep the whole history. Without it, a long chat is summarized first (below). |

- Same chat, name and history; never a copy. Inside a chat, the move happens when the reply ends: the chat closes for
  a few seconds, then open it again from the session list.
- A chat in a git worktree keeps its worktree, files and uncommitted changes.
- A chat cleared with `/clear` gets a new ID; old paths to its temp files keep working.
- Refused, with the reason: a busy chat, or one with a background task running.
- A chat over 100k tokens whose last reply is under 50 minutes old is compacted (`/compact`) on the old account
  before the move, where it is still cached. The new account then caches the summary, not the whole history. If
  compaction fails (for example, the old account is at its limit), the chat moves whole. Automatic moves do the same.
- A chat running directly in a terminal: type `/exit`, then run the command it prints.
- Results are logged in `~/.claude/account-usage/moves.log`.

### Chat memory

| Command | Does |
|---|---|
| `clam memory search <words>` | Finds past chats this account ran in this project. `--all-projects` for every project. |
| `clam memory show <ID or name>` | What happened in one chat: summary, your requests, files edited, last reply (about 900 tokens at most). |
| `clam memory recent` | The notes a new chat in this project would get. |
| `clam memory on` / `off` | Give every new chat short notes on the last 3 chats of its project (about 330 tokens). Off after install. |
| `clam memory share` / `unshare` | Let both accounts see this project's chats. |
| `clam memory forget <ID>` | Remove one chat from memory for good (the saved chat itself stays). |
| `clam memory status` | Whether notes and sync are on, and how many chats this account can see. |

Rules: an account sees only chats it has run (a moved chat is seen by both). Indexed: your requests, Claude's
replies, names of edited files. Never: tool output, commands, file contents. `<private>...</private>` is left out and
secret-looking text is masked.

### Sync between devices

| Command | Does |
|---|---|
| `clam memory sync <private repo URL>` | Once per device: connect to an empty private GitHub repo. |
| `clam sync` | Sync now (also runs every 30 minutes when a chat starts). |
| `clam memory sync off` | Stop syncing on this device and remove other devices' chats from memory here. |

Each device sends short notes on its own chats (name, last request, how it ended, summary, which account ran it) and
gets the others'. Full chats never leave the device. Public repos are refused, checked on every sync. Commits are
signed `clam`; devices are named by a random ID.

### Install and checks

| Command | Does |
|---|---|
| `clam install` | Links `claude2` and `clam` into `~/.local/bin`, links the skills, sets the status line. Safe to run again. `--force` replaces a status line it did not make. On Windows: launchers instead of links (not yet tested). |
| `clam uninstall` | Removes commands, skills, status line, memory notes and index, menu bar app, usage cache. Logins and chats stay. |
| `clam doctor` | Checks both logins, that they are separate, the status line, the commands and the connector tool list. `--json` for programs. |
| `clam menubar` / `clam menubar off` | Build and start the menu bar app / remove it. |

## Auto-routing

Use each account for what it has, with as few tokens as possible.

| Command | Does |
|---|---|
| `clam start` | New chat on the account with the most usage left, with Opus. Other `claude` options pass through (`clam start -c`, `clam start --model sonnet`). |
| `clam route` | Which account has which connector, and how many tools. No tokens: Claude Code lists them and stops before any model call. Renewed in the background once a day; `--refresh` now. |
| `clam route <connector>` | The login that has it (the one with more usage left first) and its tool names, split into read and change. |
| `clam ask <connector> [--tools a,b] [--write] [--fresh] "<plan>"` | Runs the plan on the account that has the connector, with Haiku, and prints a short answer, the saved file and one cost line. Also for big reads on a connector the chat has. |
| `clam auto on [--at 90] [--limit higher\|5h\|7d]` / `off` | When a reply ends and this background chat's account is at 90% or more, and the other is under 80%, the chat moves there. `--limit`: the higher of 5-hour and weekly (default), or only one of them; `--at` from 50 to 99. A chat moved by hand with `clam switch` is skipped from then on. Off by default. |

### How `clam ask` keeps tokens low

The idea comes from Cloudflare's [Code Mode](https://developers.cloudflare.com/agents/tools/codemode/). The model in
your chat does not load the connector's tools. It looks up the tool names (`clam route`), writes a short plan, and a
small model runs it elsewhere. The calls in between and their raw data stay there; only the answer comes back.

- Only the tools named in `--tools` are loaded; every other connector and tool is left out. Without `--tools`, all
  read tools of that connector.
- Claude Code's own instructions, hooks and skills are left out; the small model gets a short instruction instead.
- Tools that change data (create, edit, comment, send) are loaded only with `--write`. Claude asks you first. A tool
  counts as read only if its name starts with a read verb and has no change verb in it.
- A tool named in the plan that did not load (the connector changed): clam renews the tool list and tries once more.
- `clam doctor` checks the tool list: renewed in the last 2 days, made on this Claude Code version, complete.
- At most 90 seconds. Answers longer than 1,500 characters are cut in the chat; everything is in the saved file.
- Every answer and the raw connector data are saved to `~/.claude/account-usage/ask/results/` (`600`, deleted after
  7 days), one fact per line so a search returns one line. For full text or lists Haiku replies `SAVED:` with a
  two-line summary instead of copying them; Claude reads only the part it needs.
- The same request within 30 minutes comes from the saved file: no tokens. `--fresh` asks again.
- `~/.claude/account-usage/ask.log` keeps what ran (account, connector, tools, time, tokens), never what it said.

Measured on Atlassian with two chained calls: about 21k tokens on the other account (mostly cached) and 14 s; the
chat itself got 4 lines. Loading all connectors there instead took 153k tokens.

In a chat you don't type these: ask for the Jira issue, the calendar or the sheet, and Claude uses `clam ask` when
this chat's account does not have that connector.

Built on undocumented Claude Code behavior (version 2.1.333): an unknown model name stops a run after it lists its
tools, and `CLAUDE_CODE_MCP_STARTUP_WAIT_MS` makes it wait for connectors. A Claude Code update can change either.

## In a chat

Two skills come with clam, so you can ask in plain words: `clam` (accounts, usage, switching, connectors) and
`clam-memory` (past chats and sync). Type `/clam` or `/clam-memory` to call one by name.

| Say | Runs |
|---|---|
| "which account am I on?", "how much usage is left?" | `clam status` |
| "which chats are on work?" | `clam list` |
| "switch to work", "switch to personal", "switch account" | `clam switch work` |
| "switch to work and push the docs" | `clam switch work --then "push the docs"` |
| "switch to the account with more usage" | `clam switch best` |
| "move the Report chat to work" | `clam switch work --session Report` |
| "what did we decide about the voucher rules?" | `clam memory search ...`, then `memory show` |
| "turn memory on" / "off" | `clam memory on` / `off` |
| "share this project between accounts" | `clam memory share` |
| "forget that chat" | `clam memory forget <ID>` (asks first) |
| "sync my chats" | `clam sync` |
| "what's in PROJ-123?" on an account without Atlassian | `clam route atlassian mcp`, then `clam ask atlassian mcp --tools getJiraIssue "..."` |

When this chat's account does not have a connector, Claude runs the request on the account that has it
(`clam ask`) instead of asking you to reconnect it or moving the chat.

## Status line

At the bottom of every chat:

```
▶ claude  personal  5h ███░░░░░░░  33% 14:30   7d ██████░░░░  60% Thu 03  live
  claude2 work      5h ███░░░░░░░  33% 16:10   7d ░░░░░░░░░░   4% Tue 08  3m ago
```

`▶` is this chat's account. `live` = numbers from the last 2 minutes; otherwise their age. `new window` = the limit
reset and no newer number exists yet. Built-in `/usage` and `/status` can show the wrong account; use this instead.

## What clam stores

Everything is in `~/.claude/account-usage` (folder `700`): usage numbers and reset times, shown names and own
commands (`names.json`), the memory index (`memory.db`, `600`), the sync copy (`sync/`), the log of moves, the connector catalog (`route.json`) and `ask.log`, and the
probes' Claude config folders (account name and email, no login token). The menu bar app keeps its two pickers and
which alerts it already sent in macOS user defaults (`local.clam.menubar`). Login tokens stay where Claude Code keeps
them (macOS Keychain) and are never read.

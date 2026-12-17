<p align="center"><img src="docs/icon.svg" alt="clam, Claude Code account manager, logo" width="96" height="96"></p>
<h1 align="center">clam: two Claude Code accounts on one computer</h1>
<p align="center"><b>Cl</b>aude <b>a</b>ccount <b>m</b>anagement. Use two Claude Code accounts (personal and work) on one computer, without <code>/login</code> back and forth. A small
Python command-line tool and macOS menu bar app that switches accounts by prompt, moves chats between them and shows
the usage limits of both.</p>
<p align="center">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Python 3.7+" src="https://img.shields.io/badge/python-3.7%2B-3776ab">
  <img alt="macOS, Linux, Windows (Git Bash)" src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey">
</p>
<p align="center"><a href="#install-on-a-device">Install</a> · <a href="#what-it-can-do">What it can do</a> · <a href="docs/FEATURES.md">All features</a> · <a href="#develop-and-test">Develop</a></p>

clam is an independent open-source project. It is not made, endorsed or supported by Anthropic. Claude and Claude
Code are trademarks of Anthropic.

![Saying "switch to work" moves the chat from the personal to the work account: same row, same name, same ID](docs/move.svg)

## Install on a device

You need [Claude Code](https://docs.claude.com/en/docs/claude-code/setup) logged in with your first (personal) account,
git, and Python 3.7 or newer.

Tell Claude Code: **"install https://github.com/alfandysurya/clam"**. Or paste these lines
(macOS, Linux, Windows Git Bash):

```sh
curl -fsSL https://raw.githubusercontent.com/alfandysurya/clam/main/install.sh | sh
claude2 auth login   # once per device, in a normal terminal, with the second account
clam doctor          # every line OK = the two logins are separate
```

Steps per platform, and Windows/PowerShell: **[INSTALL.md](INSTALL.md)**. Update: run the same
line again. Earlier name: claude-accounts; the old command `claude-accounts` still works.

Install refuses to replace a status line or a `claude2` file that it did not make (`--force` replaces the status line).
`clam uninstall` removes the commands, skills, status line, memory notes and index, and usage cache. Logins
and saved chats stay.

## What it can do

| # | Capability | In short | Say in a chat, or run |
|---|---|---|---|
| 1 | **Two logins at once** | `claude` is personal, `claude2` is work; both stay signed in | `claude`, `claude2` |
| 2 | **Move a chat to the other account** | same chat, same name, same ID, no copy | "switch to work" |
| 3 | **See usage of both accounts** | bars for the 5-hour and weekly limits at the bottom of every chat | always on; "which account am I on?" |
| 4 | **Pick the account with more room** | moves the chat to the login with the most usage left | "switch to the account with more usage" |
| 5 | **Know which chat uses which account** | one list of every background chat | "which chats are on work?" |
| 6 | **Find past chats** | local search, separated by account; your other devices too, with sync | "what did we decide about X?" |
| 7 | **Start new chats with notes** | short notes on the last 3 chats of the project; off until you turn it on | "turn memory on" |
| 8 | **Check that it still works** | tests that the two logins are separate | `clam doctor` |
| 9 | **Mac menu bar app** | usage of both accounts, move and start chats, log in and out, rename, health | `clam menubar` |
| 10 | **Usage alerts** | notification at 85% and 95% of a limit, and when it resets | menu bar app |
| 11 | **Sync chats between devices** | short notes through your own private GitHub repo | "sync my chats", `clam sync` |
| 12 | **Your own names** | show an account as "Acme"; your own command such as `cw` | `clam rename`, `clam command` |
| 13 | **Use the other account's connectors** | Jira on work from a personal chat: a small model runs it there, only the answer comes back | ask for it, `clam ask` |
| 14 | **Start where usage is left** | new chat on the account with the most usage left, with Opus | `clam start` |
| 15 | **Move before a limit** | a background chat moves to the other account at 90% (off by default) | `clam auto on` |

**Every feature, command and option: [docs/FEATURES.md](docs/FEATURES.md).**

## Examples

The animations show made-up chats and numbers.

### Move a chat when the limit is close

Say "switch to work", "switch to personal" or "switch to the account with more usage". The bars are at the bottom of
every chat.

![The personal 5-hour bar fills from green to red, then the chat moves to the work account](docs/usage.svg)

### Use a connector of the other account

Ask as usual. When this chat's account does not have the connector, a small model reads it on the account that has
it, and only the answer comes back. The chat stays where it is.

![A personal chat asks for a Jira issue; Haiku reads it on work and the answer comes back; the chat stays on personal](docs/connector.svg)

### See and move other chats

![A list shows the account of every background chat; one of them is moved to work](docs/list.svg)

### Find a decision from a past chat

An account finds only chats it has run. "Share this project between accounts" opens one project to both.

![A search on work finds the decision; the same search on personal finds nothing](docs/memory.svg)

### Start a new chat that knows the last ones

![With memory on, a new chat starts with notes on recent chats and answers what is left to do](docs/notes.svg)

### Check that the two logins are separate

![clam doctor prints OK on every line](docs/doctor.svg)

### A working day with both accounts

| Moment | You do | What happens |
|---|---|---|
| Morning | type `claude2` in a terminal | a chat on work |
| A side question | type `claude` in another tab | a chat on personal, at the same time |
| The personal 5-hour bar turns red | say "switch to the account with more usage" | the chat moves to work; the whole chat is sent to that account |
| A work connector is needed | say "what's the status of PROJ-1234?" in a personal chat | Haiku reads Jira on work; only the answer comes back |
| Both accounts are busy | type `clam start` | a new chat with Opus on the account with the most usage left |
| Next day | say "what did we decide about the voucher rules?" | Claude finds the past chat and answers from it |

## What is shared and what is separate

| Shared by both accounts | Separate per account |
|---|---|
| settings, skills, plugins, hooks | login |
| saved chats and memory files on disk | usage limits |
| MCP servers set up on this computer | claude.ai connectors (Atlassian, Google, Notion, ...) |
| | chat memory of this tool, unless you share a project |

**The one rule to remember:** a chat keeps the login it started with, and with it that login's connectors and
limits. A connector on the other login is still usable: Claude runs that request there (see Auto-routing).

Never done: reading, copying or printing login tokens. The login stays where Claude Code keeps it (macOS Keychain; on
Linux `~/.claude-account2/.credentials.json`). It builds on the undocumented `CLAUDE_SECURESTORAGE_CONFIG_DIR` variable
([article](https://zenn.dev/tksfjt1024/articles/4c6ba677040904)). Used on macOS with Claude Code 2.1.333. Linux and
Windows (Git Bash, launchers instead of links) are written for but not tested; the menu bar app is macOS only.

## How it works

Auto-route, step by step: a new chat goes to the account with more usage left, and a connector on the other account is
read there by Haiku, with only the answer coming back.

![Animated sequence: clam start puts the chat on personal; clam route finds Jira on work for no tokens; clam ask runs a short plan with Haiku on work; the raw comments go to a saved file; the chat gets a two-line summary, greps one line and answers; the same request again comes from the file for no tokens](docs/flow.svg)

The whole flow:

```mermaid
flowchart TD
    you([You]) -->|claude, claude2, or clam start| chat[A chat on one login]
    usage[(Usage of both logins:<br/>every reply + background check)] --> start{clam start:<br/>login with most usage left, Opus}
    start --> chat
    chat -->|every reply| usage
    chat -->|needs a connector this login lacks,<br/>or a big read| route[clam route:<br/>which login has it, tool names<br/>no tokens]
    route --> ask[clam ask: Haiku on that login,<br/>only the named tools]
    ask --> file[(Saved file:<br/>answer + raw data)]
    file -->|2-line summary + path| chat
    chat -->|grep / read one part| file
    chat -->|reply ends| auto{clam auto:<br/>this login at 70% weekly,<br/>other under 60%?}
    auto -->|yes, background chat| move[Move the chat to the other login:<br/>same chat, same ID]
    move --> chat
    chat -->|switch to work| move
```

The same connector request as a diagram:

```mermaid
sequenceDiagram
    participant You
    participant Chat as Chat on personal (Opus)
    participant clam
    participant Haiku as Haiku on work
    participant Jira as Jira connector (work)
    You->>Chat: show the comments on PROJ-123
    Chat->>clam: clam route atlassian mcp
    clam-->>Chat: work, tool names (no tokens)
    Chat->>clam: clam ask atlassian mcp, 2 tools, a short plan
    clam->>Haiku: the plan, only 2 tools, no chat history
    Haiku->>Jira: getAccessibleAtlassianResources
    Haiku->>Jira: listJiraIssueComments
    Jira-->>clam: raw comments, saved to a file on this Mac
    Haiku-->>clam: SAVED: two-line summary
    clam-->>Chat: summary + file path
    Chat->>clam: grep the file for what you asked
    Chat-->>You: that part
```

## Switch account

Every chat keeps the login it started with. Switching **moves** the chat to the other login: same chat, same name,
same ID. There is never a copy.

| Say in a chat | Or run | Does |
|---|---|---|
| "switch to work" / "switch to personal" | `clam switch work` | moves this chat when the reply ends |
| "switch to work and push the docs" | `... switch work --then "push the docs"` | moves it, then carries on with the request |
| "switch to the account with more usage" | `... switch best` | picks the login with the most room left |
| "move the Report chat to work" | `... switch work --session Report` | moves another background chat (ID or name) |
| "which account am I on?" | `clam status` | `▶` marks this chat's login |
| "which chats are on work?" | `clam list` | login of every background chat |
| "new chat on work" | `claude2`, or `claude2 --bg "<prompt>"` for the session list | fresh chat |

- **Background chats** (session list): the chat closes for a few seconds, then open the same row again. A
  notification says when it is ready. `claude attach <ID>` needs a normal terminal; `!` inside a chat cannot do it.
- **Chats in a terminal**: type `/exit`, then run the one command it prints.
- Moving a chat sends the whole chat to the other account.
- **A long chat is summarized first.** Each login has its own prompt cache, so the first reply after a move reads the
  whole chat again on the new login: a 289k-token chat cost about 6% of a 5-hour limit. When a chat is over 100k
  tokens and its last reply is under 50 minutes old, clam runs `/compact` on the old login first, where the chat is
  still cached and cheap to read. The new login then reads the summary plus the fixed part of every chat (system
  prompt and tools, about 50k). Expected for that chat: about 1% instead of 6%. Add `--full` to keep the whole
  history (`clam switch work --full`). The full transcript stays on disk, so `clam memory` still finds it.
- A chat in a git worktree moves with its worktree: files, branch and uncommitted changes stay.
- A chat that was cleared with `/clear` gets a new ID when it moves. Its name, its conversation and the paths of its
  temp files stay.
- Not moved, with the reason: a chat that is busy or has a background task running.

How: a resumed background chat always keeps its saved login, so the chat is stopped, taken off the list
(`claude rm`, which keeps the conversation), and resumed under the same ID on the other login. `claude rm` deletes
the chat's temp folder, so that is set aside first and put back. It can also delete the chat's git worktree, so the
worktree is taken out of the saved state first; the resumed chat claims it again. If the new login fails to start, the chat is put
back on its old one. Results are in `~/.claude/account-usage/moves.log`.

## Auto-routing

Use each account for what it has: strong model where usage is left, connectors where they are connected, small model
for connector calls.

| Say in a chat | Or run | Does |
|---|---|---|
| "what's in PROJ-1234?" (no Atlassian here), or a big read | `clam ask "atlassian mcp" --tools getJiraIssue "<plan>"` | Haiku runs it on the account that has Atlassian; only the answer comes back |
| "which account has the calendar?" | `clam route` / `clam route google calendar` | every connector per account, and one connector's tools (read / change). No tokens |
| | `clam start` | new chat with Opus on the account with the most usage left (`clam start -c`, `--model sonnet` pass through) |
| | `clam auto on [--at 90] [--limit 7d]` / `clam auto off` | a background chat moves to the other account when its own reaches 90% (`--limit`: `higher` by default, or only `5h` or `7d`) |

**Example**, in a personal chat (Atlassian is connected on work only):

```text
> what's the status of my last 3 Jira issues?
● clam ask "atlassian mcp" --tools getAccessibleAtlassianResources,searchJiraIssuesUsingJql "1. get the cloudId.
  2. search 'assignee = currentUser() ORDER BY updated DESC', 3 results. Return only: KEY status, one per line."
  PROJ-101 Done
  PROJ-102 Done
  PROJ-103 Done
  [clam ask: Atlassian MCP on work, haiku, 2 tools, 13.7 s, 21k tokens there]
```

**Saved files:** every answer and the raw connector data are saved to `~/.claude/account-usage/ask/results/` (files
`600`, deleted after 7 days). Haiku never copies long data: for full text or lists it replies `SAVED:` with a two-line
summary, and Claude reads only the part it needs from the file (grep, or a few lines). The file has one fact per line,
so a search returns one line, not a whole page. The same request within 30 minutes comes from the file, with no tokens
anywhere (`--fresh` for new data).

**How tokens stay low** (the idea of Cloudflare's [Code Mode](https://developers.cloudflare.com/agents/tools/codemode/)):
the model in your chat never loads the connector's tools. It looks up their names (`clam route`, which Claude Code
lists without any model call), writes a short plan, and `clam ask` runs it on the other account with Haiku. There, only
the tools named in `--tools` are loaded; every other connector, Claude Code's own instructions, hooks and skills are
left out. The calls in between and their raw data stay there; only the answer comes back.

| Measured on Atlassian | Tokens on the other account | Time |
|---|---|---|
| All connectors loaded (plain `claude2 -p`) | 153k | 15 s |
| `clam ask`, 2 tools, 2 chained calls | 21k, mostly cached | 14 s |
| `clam ask`, 1 tool, 1 call | 10k | 9 s |
| All comments of one issue, copied into the chat (before saved files) | 25k there + about 1,500 in the chat | 22 s |
| The same with saved files | 22k there + about 80 in the chat | 14 s |
| The same request again within 30 minutes | 0 | instant |

- **Changing data** (create, edit, comment, transition, send): those tools load only with `--write`, and Claude asks
  you first. Without `--tools`, only the connector's read tools load. A tool counts as read only if its name starts
  with a read verb (get, list, search, ...) and has no change verb in it (`getAndUpdate` needs `--write`). It is a
  guess from the name, the only thing Claude Code tells clam, so it errs toward asking.
- **Connector changed:** when a tool named in the plan did not load, clam renews the tool list and tries once more.
- **Claude Code changed:** `clam doctor` warns when the tool list is over 2 days old, was made on another Claude Code
  version, or had connectors still connecting (the menu bar health seal turns orange). `clam route --refresh` checks
  routing again.
- **Limits per call:** 90 seconds, 1,500 characters of answer in the chat, the rest in the saved file (`--timeout`,
  `--model`, `--account` to override).
- **Which account:** the one that has the connector connected; if both, the one with the most usage left.
- **Catalog:** `~/.claude/account-usage/route.json`, renewed in the background once a day (`clam route --refresh`).
- **Log:** `~/.claude/account-usage/ask.log` keeps account, connector, tool count, time and tokens, never the content.

**Which limit counts:** for every choice (`clam start`, `clam ask`, `clam auto` unless you give `--limit`, "switch to the account with more
usage") the higher of the 5-hour and weekly use, so the one closest to blocking you. A window that has reset counts as
0%; an account with no numbers yet as 50%.

**When both accounts are high:** `clam start` and `clam ask` still use the lower one. `clam auto` moves a chat only
when the other account is at least 10 points under the level, so it never moves between two nearly full accounts.
A connector on one account only fails when that account is at its limit. Reset times are not taken into account:
92% on a 5-hour limit that resets in 10 minutes counts the same as 92% weekly.

**Automatic move** (`clam auto on`; `clam auto on --at 70 --limit 7d` = at 70% of the weekly limit) is a Stop hook: when a reply ends, it reads the saved usage numbers (no tokens).
It moves only background chats, at most once per chat per 30 minutes, and shows "clam: personal is at 92%. Moving this
chat to work (35%)". Moving sends the whole chat to the other account once. A chat you moved yourself with
`clam switch` is never moved automatically again: it stays where you put it. Off by default.

## Using only one account

clam works with one login too. You don't need `claude2`; skip `claude2 auth login`.

| Works with one account | Not useful with one account |
|---|---|
| status line with your usage (the second row shows `--`) | `clam switch`, moving chats |
| chat memory and sync between devices | `clam start` (always that one login) |
| menu bar app (one card shows "not logged in") | `clam auto` (no other login to move to) |
| `clam route` and `clam ask`: big connector reads run with Haiku and only the named tools, saved to a file, so your Opus chat reads only a few lines | |
| `clam rename`, `clam command`, usage alerts | |

`clam doctor` reports the second login as FAIL, and the menu bar health seal turns red: expected with one account.
To add the second account later, run `claude2 auth login`.

## Menu bar app (macOS)

```sh
clam menubar       # build it, start it now and at every login
clam menubar off   # remove it
```

![Menu bar panel: a card per account with animated 5-hour and weekly bars, chats, log out; sync button; menu bar choice](docs/menubar.png)

- **Menu bar icon**, about as wide as the battery icon. Choose in the panel under "Menu bar": both accounts (two thin
  bars, personal on top), one account (one bar), or numbers (`48 74`). The second picker chooses the limit:
  "Higher" (default) shows, per account, whichever of 5-hour and weekly is closest to blocking you, so one account
  can show its 5-hour use and the other its weekly use; or always "5-hour", or always "Weekly". Orange from 60%,
  red from 85%. Hover for the numbers and which limit they are.
- **Click** it for the panel: a card per account with its 5-hour and weekly bars (they grow in when it opens), reset
  times, and its chats (click a chat to copy `claude attach <ID>`). Numbers are gray like the macOS Battery menu,
  red from 85%, so they stay readable in light mode.
- **Tooltips:** hover over any button, bar, dot or picker (after 0.3 s) for what it does; a bar shows its percent and
  full reset date.
- **On each card:** new-chat icon (opens Terminal with `claude` or `claude2`), log in / log out icon, and
  double-click the name to rename it (same as `clam rename`).
- **Move a chat:** the arrows icon in a chat's row moves it to the other account, after asking (same as
  `clam switch <account> --session <ID>`). A notification says when it is done, or why not.
- **Usage alerts:** a macOS notification when an account reaches 85% and 95% of a limit (once per window), and when
  a limit that was above 85% resets.
- **Health:** a seal at the top right is green when `clam doctor` passes, orange or red otherwise (hover for the
  reason). Checked when the panel opens, at most every 10 minutes.
- **Auto move** row: whether `clam auto` is on, at which level and limit ("at 70% weekly"), and which account has
  passed it ("· personal over"). Hover for the rule; change it with `clam auto on --at N --limit 7d|5h|higher`.
- **Sync chats** indexes this Mac's chats and sends/gets notes with your other devices (see Chat memory). Same as
  `clam sync`, or say "sync my chats".
- **Log in** opens Terminal with `clam login <account>` (the browser sign-in needs it). **Log out** asks first, then
  runs Claude Code's own logout for that account only. The app only checks that a login exists; it never reads one.
- Refreshes every 30 seconds and when opened; idle accounts are refreshed like in the status line.
- Built on your Mac from `menubar/ClaudeAccounts.swift` (one SwiftUI file) with `swiftc` from the Command Line
  Tools, into `~/Applications/Clam.app`. It runs `clam status --json`; no network access of its own.

## Names and commands

| Want | Run |
|---|---|
| Show an account under your own name (menu, status line, "switch to Acme") | `clam rename work Acme` (`clam rename work`: back) |
| Your own command for an account | `clam command work cw`: `cw` starts Claude on work |
| Remove it / list them | `clam command work` / `clam command` |

`claude` and `claude2` always stay: the status line, skills and moves use them. An own command refuses names that are
already commands on your computer.

## Chat memory

Finds what happened in past chats, and can give new chats a short index of recent ones. Off until you turn it on.

| Say | Or run |
|---|---|
| "what did we decide about the voucher rules?" | `clam memory search voucher rules`, then `memory show <ID>` |
| "turn memory on" | `clam memory on`: new chats start with notes on the last 3 chats of the project |
| "share this project between accounts" | `clam memory share` |
| "forget that chat" | `clam memory forget <ID>` |
| "sync my chats with my other devices" | `clam memory sync <private repo URL>` once per device, then automatic |

- Uses the chats Claude Code already saves and its own compaction summaries, in a local search index. No second model,
  no background service, no login token, and no network unless you turn on sync. Notes add up to about 330 tokens to a new chat;
  `memory show` returns at most about 900 tokens.
- **An account sees only chats it has run**, in the same project. A moved chat is seen by both. `share` opens one
  project to both accounts. A chat whose login is unknown is seen by neither.
- Indexed: your prompts, Claude's replies, names of edited files. Never: tool output, commands, file contents, thinking.
  `<private>...</private>` is left out and secret-looking text is masked (best effort, not a guarantee).
- Deleting a saved chat removes it from memory. The index is one `600` file, unencrypted like the chats themselves.
- The account rule is a filter in this tool, not a lock: any program run by you can read the saved chats.

### Sync between devices

1. Make an **empty private** repo on GitHub (for example `clam-memory`).
2. On each device: `clam memory sync https://github.com/<you>/clam-memory.git`.

Each device then sends short notes on its own chats (name, last request, how it ended, Claude Code's summary, which
account ran it) and gets the other devices' notes. That happens every 30 minutes, when a chat starts, or now with
`clam memory sync`. Search and new-chat notes then include chats from your other devices, with the same account
rule. Full chats, files and tool output never leave the device.

- Refuses a public repo, and checks again on every sync: notes can hold work content.
- Uses your normal git login for GitHub. Commits are signed `clam`, and devices are named by a random ID, not by
  you or your computer.
- `clam memory forget <ID>` on the device that ran the chat removes it everywhere at the next sync; on another device
  it hides it there only.
- `clam memory sync off` stops it on one device. The repo stays until you delete it.

Idea from [claude-mem](https://github.com/thedotmack/claude-mem) (Apache-2.0); written from scratch, no code copied.
claude-mem has more: AI-written notes, meaning-based search, a viewer, other agents, cloud sync.

## Usage status line

```
▶ claude2 work      5h ███░░░░░░░  33% 14:30   7d ██████░░░░  60% Thu 03  live
  claude  personal  5h ███░░░░░░░  33% 16:10   7d ░░░░░░░░░░   4% Tue 08  3m ago
```

- `▶` marks the account of this session. Bars: green under 60%, orange under 85%, red above; numbers gray, red from 85%. Same colors as the menu bar app.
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
  a different one is rejected, and so is one that belongs to the other account. One report comes from one login, so
  if any of its windows is the other account's, all of it is rejected: both 5h windows can reset at the same minute,
  and the 7d window tells them apart. The probe is authoritative and runs at least hourly.
- Concurrent sessions: atomic writes; one probe per account at a time (lock, stale after 2 min).
- Probe failure, logout or 429: old numbers are kept and marked with their age; next try in 1 hour.
- Bad or missing input, corrupt cache file, unknown login folder: the line still renders.
- Everything this tool stores is in `~/.claude/account-usage` (`700`): percentages and reset times, the memory index,
  the log of moves, the connector catalog and `ask.log`, and the probe's own Claude config folders (account name and
  email, no login token).

## Limits

- `CLAUDE_SECURESTORAGE_CONFIG_DIR` is undocumented. After a Claude Code update, run `clam doctor`:
  it fails if both commands use the same login.
- Works for chats in a terminal and in the session list. A new chat started from the session list is on personal
  until you switch it. The Claude desktop app uses its own login.
- Moving a chat between accounts was tested on background chats. `/exit` plus one command, for a chat running
  directly in a terminal, was not tested in a real terminal.
- Shared history: resuming a personal chat with `claude2` sends it to the work account, and the reverse.
- `/logout` in either account can clear the shared account record. Use `claude auth login` / `claude2 auth login`
  when a login expires.
- Usage from claude.ai web shows up within 15 min, or at the next reply in that account.
- Auto-routing uses two more undocumented Claude Code behaviors (2.1.333): an unknown model name stops a run after it
  lists its tools (the free catalog), and `CLAUDE_CODE_MCP_STARTUP_WAIT_MS` makes a run wait for connectors (without
  it, the tool is sometimes not there yet). An update can change either.
- `clam ask` runs without your chat's history: the plan must carry what it needs. Big or multi-step work on the other
  account is better done there (`clam switch`).
- Automatic move was tested with stubs, not yet in a real chat.
- Summarizing before a move was tested live on a small chat (49k tokens, 14 s). The saving on a long chat is
  estimated from that run, not yet measured. The 50-minute rule assumes Claude Code's 1-hour prompt cache; an older
  chat moves whole, because summarizing it would cost the old login a full read.

## Develop and test

Work from a clone. `install.sh` run from inside a clone installs that clone, so you can try your changes:

```sh
git clone https://github.com/alfandysurya/clam.git && cd clam
python3 -I test_claude_accounts.py -v   # no packages needed, standard library only
python3 -I test_claude_memory.py -v
sh install.sh                           # install this clone, then: clam doctor
```

Menu bar picture with made-up data: `CLAUDE_ACCOUNTS_COMMAND="cat data.json" CLAUDE_ACCOUNTS_PREVIEW=out.png`, then run
the app's program in `~/Applications/Clam.app/Contents/MacOS/`.

The animations are drawn by `python3 docs/demo.py` (no other tools needed). They stay still if your system asks for
reduced motion.

Built for two accounts. A third needs code changes, not only a new row in `ACCOUNTS`.

## Your accounts and Anthropic's terms

- Use clam only with accounts that are yours. Sharing a login, or letting others use your account, breaks
  Anthropic's [Consumer Terms](https://www.anthropic.com/legal/consumer-terms).
- clam has no proxy and never handles login tokens: every request goes from the official, unmodified Claude Code
  program to Anthropic, signed in through Anthropic's own login.
- A work account usually belongs to your employer, under Anthropic's
  [Commercial Terms](https://www.anthropic.com/legal/commercial-terms); a personal account is under the Consumer
  Terms. Moving a chat, using `clam ask`, or sharing memory between them moves its content from one account to the
  other. Check your employer's rules first, and the privacy settings of your personal account.
- You are responsible for how you use your accounts, including the [Usage Policy](https://www.anthropic.com/legal/aup).

## Contributing

Issues and pull requests are welcome. Run both test files before you open a pull request, and use made-up data in
tests, pictures and examples. Security problems: see [SECURITY.md](SECURITY.md).

## More projects

Other open-source projects by [@alfandysurya](https://github.com/alfandysurya):

- [Nihongo Dojo](https://github.com/alfandysurya/nihongo-dojo): JLPT N5/N4 Japanese study app (kana, kanji, vocabulary) with spaced repetition ([live](https://alfandysurya.github.io/nihongo-dojo/)).
- [finaci-trading-bot](https://github.com/alfandysurya/finaci-trading-bot): paper-first US stock screener and trading assistant in Python.
- [Inside the Digit Machine](https://github.com/alfandysurya/digit-machine-explainer): interactive CNN explainer: draw a digit and watch a neural network read it ([live](https://alfandysurya.github.io/digit-machine-explainer/)).
- [Pockéd](https://github.com/alfandysurya/pocked): payday budgeting PWA for households, built with React and Supabase ([live](https://alfandysurya.github.io/pocked/)).

## License

[MIT](LICENSE)

---
name: switch-account
description: Move a chat between the user's two Claude Code logins (personal = claude, work = claude2), show which login a chat uses, and show usage left. Use for "switch to work", "switch to personal", "switch account", "switch to claude2", "I'm out of usage, switch", "which account am I on", "how much usage is left", "which chats are on work". Also use BEFORE diagnosing any claude.ai connector (Atlassian, Google, Notion...) that is "not connected" or returns "Server not found", and before telling the user to reconnect one - the chat may be on the wrong login.
allowed-tools: Bash(claude-accounts:*)
---

# Switch account

Each chat keeps the login it started with. Connectors and usage limits come from that login.
`switch` MOVES the chat to the other login: same chat, same name, same ID. There is never a copy.
Only a chat that was cleared with `/clear` gets a new ID; the output says so. Chats in a git worktree can be moved:
an older "Not moved: it owns a git worktree" in this chat is out of date, so run the command again.

| User wants | Run |
|---|---|
| Which account, usage left | `claude-accounts status` (the arrow marks this chat) |
| Which login every chat uses | `claude-accounts list` |
| Move this chat | `claude-accounts switch work` (or `personal`, `other`, `best` = most usage left) |
| Move, then carry on with a task they asked for | `claude-accounts switch work --then "<their request, their words>"` |
| Move another chat | `claude-accounts switch work --session <ID or name>` |
| A fresh chat | `claude-accounts switch work --new` |

`claude2`, office, team = `work`. `claude`, my own = `personal`. "Switch account" with no name = `other`.

## Rules

1. Run it once, as the last action of the reply. The move waits until this reply ends, so make no further tool
   calls. After "Moving this chat" the move is queued: never run it a second time.
2. Then tell the user, in two lines: the chat moves and closes for a few seconds; open the same row again (same
   name and ID). Do not offer `! claude attach`: it cannot work inside a chat.
3. Use `--then` only for something the user asked for in this chat that is still undone, in their words.
   Never invent one. Without it, the moved chat waits for the user.
4. If the chat holds clearly personal content and the target is work, or the reverse, say so in one line and ask
   first: the whole chat is sent to that account.
5. "Already on", "Not moved", "Not inside a chat", "To move this chat": relay the text as it is. Do not work
   around a refusal with `--fork-session` or a copy: two chats with one name confuse the user.

## A connector is "not connected"

Run `claude-accounts status` first. If the connector lives on the other login, say "this chat is on <login>;
<connector> is on <other login>" and offer to switch. Do not ask the user to reconnect it.
Never tell the accounts apart by `/status`, `/usage` or the email in `claude auth status`: both logins share one
cache, so those can show the wrong account.

`claude-accounts: command not found`: offer to install it from github.com/alfandysurya/claude-accounts.
Never read or copy login tokens, and never run `/login` or `/logout` to switch.

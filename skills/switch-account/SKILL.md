---
name: switch-account
description: Move a chat between the user's Claude logins (personal = claude, work = claude2), show which login a chat uses and usage left, log in or out. Use for "switch to work/personal", "which account am I on", "usage left", "which chats are on work", and before blaming a "not connected" claude.ai connector.
allowed-tools: Bash(clam:*), Bash(claude-accounts:*)
---

# Switch account

A chat keeps its login. Connectors and limits come from it. `switch` MOVES the chat: same chat and name, no copy.

| Want | Run |
|---|---|
| Which account, usage | `clam status` (`▶` = this chat) |
| Login of every chat | `clam list` |
| Move this chat | `clam switch work` (`personal`, `other`, `best` = most usage left) |
| Move, then do their request | `clam switch work --then "<their words>"` |
| Move another chat | `clam switch work --session <ID or name>` |
| New chat | `clam switch work --new` |
| Rename shown name / own command | `clam rename work <name>` / `clam command work <cmd>` |

`claude2`, office, team = work. `claude`, my own = personal. No name = `other`.

Rules:
1. Run `switch` once, as the last action of the reply. Never twice.
2. Then say in two lines: the chat closes for a few seconds; open the same row again. No `! claude attach`.
3. `--then` only for an undone request the user made, in their words.
4. Personal content going to work, or the reverse: say so in one line and ask first.
5. Relay "Already on", "Not moved", "To move this chat" as printed. Never work around with `--fork-session`.
   An older refusal in this chat ("owns a git worktree") is out of date: run `switch` again.
6. A `/clear`ed chat gets a new ID when moved; the output says so.

Connector "not connected": run `clam status` first. If it lives on the other login, say so and offer to switch.
Never judge the account by `/status`, `/usage` or `claude auth status` email: both logins share one cache.
Login or logout: the user runs `clam login work` / `clam logout work` in a normal terminal, or uses the menu bar app.
Never read or copy login tokens; never run `/login` or `/logout`.
`clam: command not found`: offer to install github.com/alfandysurya/clam.

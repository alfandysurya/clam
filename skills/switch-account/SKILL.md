---
name: switch-account
description: Switch between the user's two Claude Code accounts (claude = personal, claude2 = work) from a prompt, or show which account this session uses and how much usage each has left. Use for "switch to work", "switch to personal", "switch account", "use my other account", "move this chat to my work account", "I'm out of usage, switch", "switch to the account with more usage", "which account am I on", "how much usage do I have left".
allowed-tools: Bash(claude-accounts:*)
---

# Switch account

A running session cannot change its login. Switching opens the other account in a new terminal window (Terminal) or tab (iTerm),
in the same folder, on a copy of this chat (`--resume <this session> --fork-session`). This session stays as it is.

## Which account / usage left

Run `claude-accounts status` and relay the lines. `▶` marks this session's account. Do not use `/usage`,
`/status` or `claude auth status` emails: both accounts share one cache, so those can show the wrong account.

## Switch

Pick the target from the user's words:

| User says | Target |
|---|---|
| work, office, team, claude2 | `work` |
| personal, my own, claude | `personal` |
| other, switch account (no name) | `other` |
| more usage, out of usage, the free one | `best` |

Add `--new` when the user wants a fresh chat instead of this one.
Moving this chat sends all of it to the other account; if the chat looks personal and the target is work, or the
reverse, say so in one line and ask before running.

Run:

```sh
claude-accounts switch <target> [--new]
```

- "Started ... as background session <id>": this was a background session, so the copy runs in the background
  on the other account. Tell the user to open it with `claude attach <id>` (or from the session list), and that
  this session can be stopped once the new one works.
- "Opened ... in a new terminal window": tell the user it is ready, and that they can close this session
  with `/exit`. macOS may ask once to let this app control Terminal or iTerm; the user must allow it.
- "Run this in a terminal ...": the terminal could not be opened automatically (other terminal app, the
  desktop app, or a background session). Give the user that command exactly, to paste into a new terminal window.
- "Already on ...": say so; nothing changes.
- `claude-accounts: command not found`: the tool is not installed on this device; offer to install it from
  github.com/alfandysurya/claude-accounts.

## A session that started on the wrong account

Symptom: work connectors (Atlassian, Google Drive, ...) "not connected" or "Server not found" in a session the
user meant for work. A session keeps the login it started with, so move it. From the session's folder:

```sh
claude-accounts switch work --session <session id> --bg
```

`claude agents --json --all` lists sessions with their `sessionId` and `cwd`.

Never read or copy login tokens, and never run `/login` or `/logout` to switch.

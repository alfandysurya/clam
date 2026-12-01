# clam: notes for Claude

clam = Claude account management (earlier name: claude-accounts). When the user asks to install, set up, update or remove clam on this device,
follow [INSTALL.md](INSTALL.md): the install line for the user's platform, the second login (the user does it),
`clam doctor`, and its "For Claude" section.

Rules:
- Never read, print or copy login tokens (Keychain items, `.credentials.json`). The tool never needs them.
- Never use `/usage`, `/status` or the email in `claude auth status` to tell the accounts apart: both accounts
  share `~/.claude.json`, so those show one account's data for the other. Use the status line or
  `subscriptionType`.
- Memory is off after install. Run `clam memory on` or `share` only when the user asks for it.
- Tests: `python3 -I test_claude_accounts.py` and `python3 -I test_claude_memory.py`.

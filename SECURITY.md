# Security

clam never reads, stores or sends Claude login tokens. Each login stays in the place Claude Code keeps it (the
macOS Keychain or `.credentials.json` in that login's config folder), and every request goes from the official
Claude Code program straight to Anthropic.

To report a security problem, use **Report a vulnerability** on the repository's Security tab, so the report stays
private until it is fixed. Please do not open a public issue for it.

Include what you ran, what happened, and your platform. Do not include login tokens, chat transcripts or other
personal data.

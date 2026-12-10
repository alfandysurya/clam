# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-10

First tagged release.

### Added
- Two Claude Code accounts (personal and work) on one computer with shared config, and a usage status line.
- Switch account by prompt, including background sessions; move chats between logins (summarizing long ones first).
- Auto-routing: use connectors through the account that has them, and start where usage is left
  (`clam auto --limit higher|5h|7d`).
- Chat memory, with sync between devices through a private git repo.
- macOS menu bar app with log in and out, usage bars and automatic move status.
- Install on macOS, Linux and Windows (INSTALL.md), `clam doctor`, and the `clam` and `clam-memory` skills.
- Contribution guide, Code of Conduct, issue and pull request templates.
- Logo and icon (`docs/icon.svg`).
- This changelog and semantic versioning, starting at 0.1.0.

### Fixed
- The other login's usage shown as this one's, and the shared 5-hour reset (#2).
- Windows UTF-8 environment encoding in tests (#1).

[Unreleased]: https://github.com/alfandysurya/clam/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/alfandysurya/clam/releases/tag/v0.1.0

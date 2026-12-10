# Contributing to clam

Thanks for wanting to help. Bug reports, ideas and pull requests are all welcome.
By taking part you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Report a bug or suggest an idea
Open an [issue](https://github.com/alfandysurya/clam/issues/new/choose) and pick the bug report or feature request form.
For a security problem, don't open an issue: see [SECURITY.md](SECURITY.md).

## Set up
```sh
git clone https://github.com/alfandysurya/clam.git
cd clam
```

## Before you open a pull request
Run the checks:
```sh
python3 -I test_claude_accounts.py
python3 -I test_claude_memory.py
```

- clam must never read, print or copy login tokens (Keychain items, `.credentials.json`). Changes that do will not be merged.
- Keep to the Python standard library; clam has no dependencies.
- Add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md) for anything a user would notice.

## Pull requests
1. Fork the repository and create a branch from `main`.
2. Keep each pull request to one change, and explain what it does and why.
3. `main` is protected: every change goes through a pull request, and the checks must pass before it is merged.

## Versioning
The project uses [semantic versioning](https://semver.org). The maintainer picks the version number when releasing,
moves the **Unreleased** entries in CHANGELOG.md under it, and publishes a GitHub release.

## License
By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).

#!/bin/sh
# Install or update clam on this device. Safe to run again.
#   git clone https://github.com/alfandysurya/clam.git ~/.local/share/clam
#   sh ~/.local/share/clam/install.sh
# Extra arguments go to `claude_accounts.py install` (for example --force).
set -eu
URL="${CLAUDE_ACCOUNTS_URL:-https://github.com/alfandysurya/clam.git}"
DIR="${CLAUDE_ACCOUNTS_DIR:-$HOME/.local/share/clam}"
[ -d "$DIR" ] || [ ! -d "$HOME/.local/share/claude-accounts/.git" ] || DIR=$HOME/.local/share/claude-accounts   # earlier name

PY=
for p in python3 python py; do   # Windows (Git Bash): python3 may be a Microsoft Store stub that does not run
  if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 7))' 2>/dev/null; then PY=$(command -v "$p"); break; fi
done
if [ -z "$PY" ]; then
  echo "python3 (3.7 or newer) is required. macOS: xcode-select --install. Windows: python.org installer" >&2; exit 1
fi

HERE=$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)
if [ -n "$HERE" ] && [ -f "$HERE/claude_accounts.py" ]; then
  DIR=$HERE                                   # run from a clone: use it as is
elif [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only -q             # update an earlier install
else
  command -v git >/dev/null || { echo "git is required" >&2; exit 1; }
  mkdir -p "$(dirname "$DIR")"
  git clone -q "$URL" "$DIR"
fi

"$PY" -I -X utf8 "$DIR/claude_accounts.py" install "$@"
command -v claude >/dev/null || echo "Claude Code is not on PATH yet: install it first, then run clam doctor."

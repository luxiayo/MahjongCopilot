#!/bin/bash
# Launch MahjongCopilot GUI (works from any CWD, including via symlink)
SELF="$(readlink -f "$0" 2>/dev/null || echo "$0")"
cd "$(dirname "$SELF")/.." || exit 1
exec ./venv/bin/python main.py "$@"

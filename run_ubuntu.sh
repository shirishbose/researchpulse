#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$REPO_DIR/.venv/bin/python" "$REPO_DIR/scripts/launch_widget.py" "$@"

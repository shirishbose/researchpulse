#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"
export PYTHONPATH="$REPO_DIR${PYTHONPATH:+:$PYTHONPATH}"
unset QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH

if [[ ! -t 2 ]]; then
  mkdir -p "$REPO_DIR/data"
  exec 2>>"$REPO_DIR/data/desktop_error.log"
fi

exec "$REPO_DIR/.venv/bin/python" -m researchpulse.main "$@"

#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$REPO_DIR/.venv"

echo "==> Installing ResearchPulse in $REPO_DIR"
if [[ -x /usr/bin/python3 ]] && /usr/bin/python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
  PYTHON_BIN="/usr/bin/python3"
else
  PYTHON_BIN="python3"
fi

"$PYTHON_BIN" -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip >/dev/null
"$VENV_DIR/bin/pip" install -r "$REPO_DIR/requirements.txt"

"$VENV_DIR/bin/python" -c "import site, pathlib, sys; p = pathlib.Path(site.getsitepackages()[0]) / 'researchpulse.pth'; p.write_text(sys.argv[1] + '\n', encoding='utf-8')" "$REPO_DIR"

chmod +x "$REPO_DIR/run_ubuntu.sh" "$REPO_DIR/uninstall_ubuntu.sh" "$REPO_DIR/install_ubuntu.sh"

APP_DIR="$HOME/.local/share/applications"
mkdir -p "$APP_DIR"
rm -f "$APP_DIR/geopulse.desktop" "$HOME/.config/autostart/geopulse.desktop"
DESKTOP_FILE="$APP_DIR/researchpulse.desktop"

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=ResearchPulse
Comment=Visual scientific literature brief & live study search
Path=$REPO_DIR
Exec=$REPO_DIR/run_ubuntu.sh
Icon=$REPO_DIR/scripts/researchpulse.svg
Terminal=false
Categories=Science;Education;Utility;
StartupNotify=true
StartupWMClass=researchpulse
EOF

chmod +x "$DESKTOP_FILE"
update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
echo "==> Created desktop launcher: $DESKTOP_FILE"

if [[ "${1:-}" == "--autostart" ]]; then
  AUTOSTART_DIR="$HOME/.config/autostart"
  mkdir -p "$AUTOSTART_DIR"
  sed 's|run_ubuntu.sh|run_ubuntu.sh --minimized|' "$DESKTOP_FILE" > "$AUTOSTART_DIR/researchpulse.desktop"
  chmod +x "$AUTOSTART_DIR/researchpulse.desktop"
  echo "==> Enabled login autostart: $AUTOSTART_DIR/researchpulse.desktop"
fi

echo "==> Installation complete. Launch with: $REPO_DIR/run_ubuntu.sh"

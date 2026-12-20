#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$REPO_DIR/.venv"

echo "==> Installing GeoPulse in $REPO_DIR"
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip >/dev/null
"$VENV_DIR/bin/pip" install -r "$REPO_DIR/requirements.txt"

chmod +x "$REPO_DIR/run_ubuntu.sh" "$REPO_DIR/uninstall_ubuntu.sh" "$REPO_DIR/install_ubuntu.sh"

APP_DIR="$HOME/.local/share/applications"
mkdir -p "$APP_DIR"
DESKTOP_FILE="$APP_DIR/geopulse.desktop"

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=GeoPulse Research Radar
Comment=Live geophysics and seismology literature widget
Exec=$REPO_DIR/run_ubuntu.sh
Icon=$REPO_DIR/scripts/geopulse.svg
Terminal=false
Categories=Science;Education;Utility;
StartupNotify=true
StartupWMClass=GeoPulseWidget
EOF

chmod +x "$DESKTOP_FILE"
echo "==> Created desktop launcher: $DESKTOP_FILE"

if [[ "${1:-}" == "--autostart" ]]; then
  AUTOSTART_DIR="$HOME/.config/autostart"
  mkdir -p "$AUTOSTART_DIR"
  cp "$DESKTOP_FILE" "$AUTOSTART_DIR/geopulse.desktop"
  echo "==> Enabled login autostart: $AUTOSTART_DIR/geopulse.desktop"
fi

echo "==> Installation complete. Launch with: $REPO_DIR/run_ubuntu.sh"

#!/usr/bin/env bash
set -euo pipefail

rm -f "$HOME/.local/share/applications/geopulse.desktop"
rm -f "$HOME/.config/autostart/geopulse.desktop"
pkill -f "geopulse.main" >/dev/null 2>&1 || true

echo "==> Removed GeoPulse desktop launchers and stopped background server."

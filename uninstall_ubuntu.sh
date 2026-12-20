#!/usr/bin/env bash
set -euo pipefail

rm -f "$HOME/.local/share/applications/researchpulse.desktop"
rm -f "$HOME/.config/autostart/researchpulse.desktop"
rm -f "$HOME/.local/share/applications/geopulse.desktop"
rm -f "$HOME/.config/autostart/geopulse.desktop"
pkill -f "[r]esearchpulse.main" >/dev/null 2>&1 || true

echo "==> Removed ResearchPulse desktop launchers and stopped running instance."

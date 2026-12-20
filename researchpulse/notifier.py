"""Cross-platform OS desktop notification helper for ResearchPulse."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config_manager import REPO_ROOT

ICON_PATH = REPO_ROOT / "scripts" / "researchpulse.svg"


def send_desktop_notification(papers: list[dict[str, Any]]) -> bool:
    """Send a non-blocking OS desktop notification summarizing new high-score papers."""
    if not papers:
        return False

    count = len(papers)
    top = papers[0]
    headline = (
        f"ResearchPulse: {count} New High-Match Paper{'s' if count > 1 else ''}"
    )
    top_title = (top.get("title") or "New paper").strip()
    if len(top_title) > 95:
        top_title = top_title[:92] + "..."
    journal = top.get("journal") or "Science"
    body = f"[{int(top.get('score', 0))}] {top_title} ({journal})"
    if count > 1:
        body += f"\n+ {count - 1} more in your ResearchPulse feed"

    try:
        if sys.platform.startswith("linux"):
            notify_bin = shutil.which("notify-send")
            if not notify_bin:
                return False
            cmd = [notify_bin, "-a", "ResearchPulse"]
            if ICON_PATH.exists():
                cmd.extend(["-i", str(ICON_PATH)])
            cmd.extend([headline, body])
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True

        if sys.platform == "win32":
            safe_head = headline.replace("'", "''")
            safe_body = body.replace("\n", " | ").replace("'", "''")
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                "$n.Icon = [System.Drawing.SystemIcons]::Information; "
                "$n.Visible = $true; "
                f"$n.ShowBalloonTip(5000, '{safe_head}', '{safe_body}', "
                "[System.Windows.Forms.ToolTipIcon]::Info); "
                "Start-Sleep -Seconds 6; $n.Dispose()"
            )
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
    except Exception:
        return False

    return False

"""Cross-platform launcher for GeoPulse desktop widget window."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


def server_ready(url: str) -> bool:
    """Return True if the local GeoPulse API responds HTTP 200."""
    try:
        with urllib.request.urlopen(f"{url}/api/status", timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def spawn_server(host: str, port: int) -> None:
    """Start the FastAPI background daemon detached from the launcher."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log_path = DATA_DIR / "geopulse.log"
    log_fh = log_path.open("a", encoding="utf-8")

    cmd = [sys.executable, "-m", "geopulse.main", "--host", host, "--port", str(port)]
    kwargs: dict = {
        "cwd": str(REPO_ROOT),
        "stdout": log_fh,
        "stderr": log_fh,
        "stdin": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NO_WINDOW", 0x08000000
        )
        kwargs["creationflags"] = creationflags
    else:
        kwargs["start_new_session"] = True

    subprocess.Popen(cmd, **kwargs)


def find_chromium_browser() -> str | None:
    """Locate an installed Chromium-family browser supporting --app widget mode."""
    if sys.platform == "win32":
        candidates = [
            shutil.which("msedge"),
            shutil.which("chrome"),
            shutil.which("brave"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
        for path in candidates:
            if path and Path(path).exists():
                return path
        return None

    for name in ("google-chrome", "microsoft-edge", "brave-browser", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def open_widget_window(url: str) -> str:
    """Open GeoPulse as a frameless compact desktop widget (or default browser fallback)."""
    browser = find_chromium_browser()
    if browser:
        profile_dir = DATA_DIR / "widget-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            browser,
            f"--app={url}",
            "--window-size=450,860",
            "--class=GeoPulseWidget",
            f"--user-data-dir={profile_dir}",
        ]
        kwargs: dict = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "stdin": subprocess.DEVNULL,
        }
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        subprocess.Popen(cmd, **kwargs)
        return browser

    webbrowser.open(url)
    return "default-browser"


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch GeoPulse Desktop Widget")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-spawn-server", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    if args.check_only:
        browser = find_chromium_browser()
        print(f"url={url} browser={browser or 'default-browser'} ready={server_ready(url)}")
        return

    if not server_ready(url) and not args.no_spawn_server:
        spawn_server(args.host, args.port)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if server_ready(url):
                break
            time.sleep(0.25)

    open_widget_window(url)


if __name__ == "__main__":
    main()

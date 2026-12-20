"""Direct OS browser launcher with sanitized library environment."""

from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

DOI_PREFIX_RE = re.compile(r"^10\.\d{4,9}/", re.IGNORECASE)

LINUX_BROWSER_MAP = {
    "brave": ["brave-browser", "brave"],
    "chrome": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"],
    "firefox": ["firefox"],
    "edge": ["microsoft-edge", "microsoft-edge-stable"],
}

DESKTOP_TO_BINARY = [
    ("brave", "brave-browser"),
    ("google-chrome", "google-chrome"),
    ("chrome", "google-chrome"),
    ("chromium", "chromium"),
    ("firefox", "firefox"),
    ("microsoft-edge", "microsoft-edge"),
]

BLOCKED_ENV_KEYS = (
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
    "QML2_IMPORT_PATH",
    "QT_STYLE_OVERRIDE",
)

ISOLATED_PATH_TOKENS = (
    ".venv",
    "/venv/",
    "\\venv\\",
    "anaconda",
    "miniconda",
    "conda",
    "pyqt6",
    "pyqt5",
    "pyside",
    "oneapi",
    "libold",
)


def normalize_url(url_or_doi: str) -> str:
    """Validate and normalize an article URL or bare DOI for safe external opening."""
    raw = (url_or_doi or "").strip()
    if not raw:
        return ""
    if DOI_PREFIX_RE.match(raw):
        return f"https://doi.org/{raw}"
    lower = raw.lower()
    if lower.startswith("https://") or lower.startswith("http://"):
        return raw
    return ""


def build_clean_browser_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Strip Python venv/Qt runtime variables so system browsers load native libraries cleanly."""
    env = dict(os.environ if base_env is None else base_env)
    for key in BLOCKED_ENV_KEYS:
        env.pop(key, None)

    ld_path = env.get("LD_LIBRARY_PATH", "")
    if ld_path:
        kept = [
            seg
            for seg in ld_path.split(os.pathsep)
            if seg and not any(tok in seg.lower() for tok in ISOLATED_PATH_TOKENS)
        ]
        if kept:
            env["LD_LIBRARY_PATH"] = os.pathsep.join(kept)
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env


@functools.lru_cache(maxsize=1)
def detect_linux_default_browser_binary() -> str | None:
    """Resolve the active Linux default HTTPS browser binary (e.g. brave-browser)."""
    clean_env = build_clean_browser_env()
    desktop_id = ""
    for cmd in (
        ["xdg-mime", "query", "default", "x-scheme-handler/https"],
        ["xdg-settings", "get", "default-web-browser"],
    ):
        if not shutil.which(cmd[0]):
            continue
        try:
            out = subprocess.check_output(
                cmd, env=clean_env, stderr=subprocess.DEVNULL, timeout=1.5
            ).decode("utf-8", errors="ignore").strip().lower()
            if out:
                desktop_id = out
                break
        except Exception:
            continue

    for token, binary in DESKTOP_TO_BINARY:
        if token in desktop_id:
            found = shutil.which(binary)
            if found:
                return found
    return None


def _find_windows_browser(preferred: str) -> str | None:
    win_candidates = {
        "brave": [
            shutil.which("brave"),
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ],
        "chrome": [
            shutil.which("chrome"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ],
        "edge": [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "firefox": [
            shutil.which("firefox"),
            r"C:\Program Files\Mozilla Firefox\firefox.exe",
            r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
        ],
    }
    for path in win_candidates.get(preferred, []):
        if path and Path(path).exists():
            return path
    return None


def open_url(url_or_doi: str, preferred_browser: str = "system") -> bool:
    """Open an article URL directly in Brave, Chrome, or the OS active browser."""
    url = normalize_url(url_or_doi)
    if not url:
        return False

    pref = (preferred_browser or "system").strip().lower()
    clean_env = build_clean_browser_env()

    try:
        if sys.platform.startswith("linux"):
            target_bin: str | None = None
            if pref != "system":
                for cand in LINUX_BROWSER_MAP.get(pref, []):
                    found = shutil.which(cand)
                    if found:
                        target_bin = found
                        break
            if not target_bin:
                target_bin = detect_linux_default_browser_binary()

            if target_bin:
                subprocess.Popen(
                    [target_bin, url],
                    env=clean_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True

            if shutil.which("xdg-open"):
                subprocess.Popen(
                    ["xdg-open", url],
                    env=clean_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True

        elif sys.platform == "win32":
            if pref != "system":
                win_bin = _find_windows_browser(pref)
                if win_bin:
                    subprocess.Popen(
                        [win_bin, url],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        stdin=subprocess.DEVNULL,
                    )
                    return True
            os.startfile(url)  # type: ignore[attr-defined]
            return True

        elif sys.platform == "darwin":
            app_names = {
                "brave": "Brave Browser",
                "chrome": "Google Chrome",
                "firefox": "Firefox",
                "edge": "Microsoft Edge",
            }
            cmd = ["open"]
            if pref in app_names:
                cmd.extend(["-a", app_names[pref]])
            cmd.append(url)
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True

        return webbrowser.open_new_tab(url)
    except Exception:
        try:
            return webbrowser.open_new_tab(url)
        except Exception:
            return False

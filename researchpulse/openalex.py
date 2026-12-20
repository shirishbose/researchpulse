"""OpenAlex API-key handling and rate-limit awareness (free key: openalex.org/settings/api)."""

from __future__ import annotations

import os
import time
from urllib.parse import quote

_KEY_CACHE: tuple[float, str] = (0.0, "")
rate_limited_at: float = 0.0

BUDGET_MESSAGE = (
    "OpenAlex's free daily budget for this network is used up. Add a free API key in "
    "Setup > Browser & Sync (get one at openalex.org/settings/api) or try again later."
)


def get_api_key() -> str:
    """Return the OpenAlex API key from env OPENALEX_API_KEY or user settings."""
    global _KEY_CACHE
    env_key = os.environ.get("OPENALEX_API_KEY", "").strip()
    if env_key:
        return env_key
    now = time.monotonic()
    if now - _KEY_CACHE[0] < 20.0:
        return _KEY_CACHE[1]
    key = ""
    try:
        from .config_manager import ConfigManager

        key = str((ConfigManager().load_config().get("settings") or {}).get("openalex_api_key") or "").strip()
    except Exception:
        key = ""
    _KEY_CACHE = (now, key)
    return key


def with_key(url: str) -> str:
    """Append api_key to OpenAlex URLs when a key is configured."""
    if "api.openalex.org" not in url or "api_key=" in url:
        return url
    key = get_api_key()
    if not key:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}api_key={quote(key, safe='')}"


def note_response(status_code: int) -> None:
    """Record a 429 so the UI can explain empty results."""
    global rate_limited_at
    if status_code == 429:
        rate_limited_at = time.monotonic()


def recently_rate_limited(window: float = 120.0) -> bool:
    return rate_limited_at > 0 and (time.monotonic() - rate_limited_at) < window

"""OpenAlex API-key handling and rate-limit awareness (free key: openalex.org/settings/api)."""

from __future__ import annotations

import os
import time
from urllib.parse import quote

_KEY_CACHE: tuple[float, str, bool] = (0.0, "", True)
rate_limited_at: float = 0.0

BUDGET_MESSAGE = (
    "OpenAlex's free daily budget for this network is used up. Add a free API key in "
    "Setup > Browser & Sync (or enable Crossref-only mode) and try again."
)


def invalidate_cache() -> None:
    """Clear cached OpenAlex settings after user saves Preferences."""
    global _KEY_CACHE
    _KEY_CACHE = (0.0, "", True)


def _load_cached() -> tuple[str, bool]:
    global _KEY_CACHE
    now = time.monotonic()
    if now - _KEY_CACHE[0] < 15.0:
        return _KEY_CACHE[1], _KEY_CACHE[2]
    key = ""
    enabled = True
    try:
        from .config_manager import ConfigManager

        settings = ConfigManager().load_config().get("settings") or {}
        key = str(settings.get("openalex_api_key") or "").strip()
        enabled = bool(settings.get("use_openalex", True))
    except Exception:
        key, enabled = "", True
    _KEY_CACHE = (now, key, enabled)
    return key, enabled


def is_enabled() -> bool:
    """Return False when the user enabled No-OpenAlex (Crossref + RSS only) mode."""
    return _load_cached()[1]


def get_api_key() -> str:
    """Return the OpenAlex API key from env OPENALEX_API_KEY or user settings."""
    env_key = os.environ.get("OPENALEX_API_KEY", "").strip()
    if env_key:
        return env_key
    return _load_cached()[0]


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

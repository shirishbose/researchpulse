"""Configuration, academic field scopes, and domain synonym management for ResearchPulse."""

from __future__ import annotations

import copy
import re
import shutil
import threading
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"
DEFAULT_CONFIG_PATH = CONFIG_DIR / "default_config.yaml"
USER_CONFIG_PATH = DATA_DIR / "user_config.yaml"
SYNONYMS_PATH = CONFIG_DIR / "domain_synonyms.yaml"

FIELD_SCOPES: list[tuple[str, str]] = [
    ("all", "All Research Fields"),
    ("19", "Earth & Planetary Sciences"),
    ("31", "Physics & Astronomy"),
    ("17", "Computer Science"),
    ("23", "Environmental Science"),
    ("22", "Engineering"),
    ("16", "Chemistry"),
    ("13", "Biochemistry & Molecular Biology"),
    ("27", "Medicine"),
]


def slugify_id(prefix: str, text: str) -> str:
    """Create a URL-safe identifier from user text."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    slug = slug[:48] or "item"
    return f"{prefix}-{slug}"


class ConfigManager:
    """Thread-safe YAML configuration manager backed by data/user_config.yaml."""

    def __init__(
        self,
        user_config_path: Path | None = None,
        default_config_path: Path | None = None,
        synonyms_path: Path | None = None,
    ) -> None:
        self.user_config_path = user_config_path or USER_CONFIG_PATH
        self.default_config_path = default_config_path or DEFAULT_CONFIG_PATH
        self.synonyms_path = synonyms_path or SYNONYMS_PATH
        self._lock = threading.RLock()
        self.ensure_initialized()

    def ensure_initialized(self) -> None:
        """Copy default_config.yaml to user_config.yaml on first run if missing."""
        with self._lock:
            self.user_config_path.parent.mkdir(parents=True, exist_ok=True)
            if not self.user_config_path.exists():
                shutil.copy2(self.default_config_path, self.user_config_path)

    def load_config(self) -> dict[str, Any]:
        """Load and migrate user configuration merged with defaults."""
        with self._lock:
            self.ensure_initialized()
            with self.user_config_path.open("r", encoding="utf-8") as fh:
                user_cfg = yaml.safe_load(fh) or {}
            with self.default_config_path.open("r", encoding="utf-8") as fh:
                default_cfg = yaml.safe_load(fh) or {}

            migrated = False
            merged_settings = copy.deepcopy(default_cfg.get("settings", {}))
            merged_settings.update(user_cfg.get("settings") or {})

            # Migrate v0.2 light/dark theme tokens to v1.0 named palettes
            if merged_settings.get("theme") == "light":
                merged_settings["theme"] = "paper"
                migrated = True
            elif merged_settings.get("theme") == "dark":
                merged_settings["theme"] = "slate"
                migrated = True

            # Preserve or seed quick_keywords
            if "quick_keywords" in user_cfg and isinstance(user_cfg["quick_keywords"], list):
                quick_keywords = [str(k).strip() for k in user_cfg["quick_keywords"] if str(k).strip()]
            else:
                quick_keywords = list(default_cfg.get("quick_keywords") or [])
                migrated = True

            # Merge any newly added default journals and repair broken legacy GJI RSS URL
            user_journals = list(user_cfg.get("journals") or [])
            for j in user_journals:
                if j.get("id") == "gji" and "site_5295/3161.xml" in (j.get("rss_url") or ""):
                    j["rss_url"] = ""
                    j["issn"] = "0956-540X"
                    j["openalex_source_id"] = "S108821158"
                    migrated = True

            existing_j_ids = {j.get("id") for j in user_journals if j.get("id")}
            prepend_journals: list[dict[str, Any]] = []
            for dj in default_cfg.get("journals") or []:
                if dj.get("id") and dj["id"] not in existing_j_ids:
                    prepend_journals.append(copy.deepcopy(dj))
                    migrated = True
            merged_journals = prepend_journals + user_journals

            result = {
                "settings": merged_settings,
                "quick_keywords": quick_keywords,
                "plans": list(user_cfg.get("plans") or []),
                "researchers": list(user_cfg.get("researchers") or []),
                "journals": merged_journals,
            }
            if migrated:
                self.save_config(result)
            return result

    def save_config(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Persist configuration atomically to user_config.yaml."""
        with self._lock:
            self.user_config_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.user_config_path.with_suffix(".yaml.tmp")
            with tmp_path.open("w", encoding="utf-8") as fh:
                yaml.safe_dump(cfg, fh, sort_keys=False, allow_unicode=True)
            tmp_path.replace(self.user_config_path)
            return copy.deepcopy(cfg)

    def load_synonyms(self) -> dict[str, Any]:
        """Load domain synonym rules from config/domain_synonyms.yaml."""
        with self._lock:
            with self.synonyms_path.open("r", encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Update settings fields and persist."""
        with self._lock:
            cfg = self.load_config()
            for key, value in updates.items():
                if value is not None:
                    cfg["settings"][key] = value
            return self.save_config(cfg)["settings"]

    def set_quick_keywords(self, keywords: list[str]) -> list[str]:
        """Persist deduplicated front-bar quick keywords."""
        with self._lock:
            cfg = self.load_config()
            cleaned: list[str] = []
            seen: set[str] = set()
            for kw in keywords:
                val = str(kw).strip()
                if val and val.lower() not in seen:
                    seen.add(val.lower())
                    cleaned.append(val)
            cfg["quick_keywords"] = cleaned
            self.save_config(cfg)
            return cleaned

    def _unique_id(self, existing: list[dict[str, Any]], prefix: str, title: str) -> str:
        base = slugify_id(prefix, title)
        taken = {item.get("id") for item in existing}
        if base not in taken:
            return base
        idx = 2
        while f"{base}-{idx}" in taken:
            idx += 1
        return f"{base}-{idx}"

    def add_item(self, section: str, item: dict[str, Any], id_prefix: str, label_key: str) -> dict[str, Any]:
        """Add an entry to plans, researchers, or journals."""
        with self._lock:
            cfg = self.load_config()
            items = cfg[section]
            new_item = copy.deepcopy(item)
            if not new_item.get("id"):
                new_item["id"] = self._unique_id(items, id_prefix, new_item.get(label_key, "item"))
            items.append(new_item)
            self.save_config(cfg)
            return new_item

    def update_item(self, section: str, item_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        """Update an entry in plans, researchers, or journals by id."""
        with self._lock:
            cfg = self.load_config()
            for item in cfg[section]:
                if item.get("id") == item_id:
                    for k, v in updates.items():
                        if v is not None:
                            item[k] = v
                    self.save_config(cfg)
                    return copy.deepcopy(item)
            return None

    def delete_item(self, section: str, item_id: str) -> bool:
        """Delete an entry in plans, researchers, or journals by id."""
        with self._lock:
            cfg = self.load_config()
            before = len(cfg[section])
            cfg[section] = [item for item in cfg[section] if item.get("id") != item_id]
            if len(cfg[section]) == before:
                return False
            self.save_config(cfg)
            return True

#!/usr/bin/env python3
"""Export the latest ResearchPulse journal feed to docs/feed.json for GitHub Pages."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from researchpulse.collectors import CollectorService, deduplicate_papers, is_acceptable_manuscript
from researchpulse.config_manager import ConfigManager
from researchpulse.db import Database
from researchpulse.query_engine import QueryEngine


async def build_feed(sync_fresh: bool = True, max_items: int = 240) -> dict:
    cfg_mgr = ConfigManager()
    db = Database()
    qe = QueryEngine(cfg_mgr)
    collector = CollectorService(db, cfg_mgr, qe)

    if sync_fresh:
        await collector.sync_all(scope="all")

    data = db.get_featured_and_latest(days=0, sort="relevant", limit=max_items, offset=0, max_featured=6)
    cfg = cfg_mgr.load_config()

    def _pack(p: dict) -> dict:
        return {
            "canonical_id": p.get("canonical_id") or "",
            "doi": p.get("doi") or "",
            "title": p.get("title") or "",
            "authors": (p.get("authors") or [])[:8],
            "journal": p.get("journal") or "",
            "issn": p.get("issn") or "",
            "pub_date": p.get("pub_date") or "",
            "url": p.get("url") or "",
            "abstract": (p.get("abstract") or "")[:900],
            "image_url": p.get("image_url") or "",
            "cited_by_count": int(p.get("cited_by_count") or 0),
            "score": round(float(p.get("score") or 0.0), 1),
            "matched_terms": p.get("matched_terms") or [],
            "doc_type": p.get("doc_type") or "article",
        }

    featured = [_pack(p) for p in deduplicate_papers([x for x in data["featured"] if is_acceptable_manuscript(x)])[:6]]
    latest = [_pack(p) for p in deduplicate_papers([x for x in data["latest"] if is_acceptable_manuscript(x)])[:max_items]]
    journals = [
        {"id": j.get("id"), "name": j.get("name"), "short_name": j.get("short_name"), "issn": j.get("issn") or ""}
        for j in cfg.get("journals", [])
        if j.get("enabled", True)
    ]

    db.close()
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "quick_keywords": cfg.get("quick_keywords") or [
            "Slab tear Myanmar",
            "Crustal thickening Arunachal",
            "LgQ tomography",
            "Thermochemical modelling",
        ],
        "journals": journals,
        "featured": featured,
        "latest": latest,
    }


def main() -> int:
    sync_fresh = "--no-sync" not in sys.argv
    out_path = REPO_ROOT / "docs" / "feed.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = asyncio.run(build_feed(sync_fresh=sync_fresh))
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Exported {len(payload['latest'])} articles + {len(payload['featured'])} featured to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

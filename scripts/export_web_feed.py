#!/usr/bin/env python3
"""Export the latest ResearchPulse published manuscripts + figure URLs to docs/feed.json."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from researchpulse.collectors import (
    USER_AGENT,
    CollectorService,
    deduplicate_papers,
    is_acceptable_manuscript,
    is_preprint_paper,
)
from researchpulse.config_manager import ConfigManager
from researchpulse.db import Database
from researchpulse.query_engine import QueryEngine
from researchpulse.thumbnails import build_deterministic_figure_url

ELS_PII_RE = re.compile(r"pii/(S[0-9X]{16})", re.IGNORECASE)


async def _resolve_elsevier_pii(client: httpx.AsyncClient, paper: dict) -> str:
    url = paper.get("url") or ""
    doi = (paper.get("doi") or "").strip()
    m = ELS_PII_RE.search(url)
    pii = m.group(1).upper() if m else ""
    if not pii:
        m2 = re.search(r"1-s2\.0-(S[0-9X]{16})", paper.get("image_url") or "", re.IGNORECASE)
        if m2:
            pii = m2.group(1).upper()
    if not pii and doi.startswith("10.1016/"):
        try:
            r = await client.get(f"https://api.crossref.org/works/{doi}")
            if r.status_code == 200:
                for alt in (r.json().get("message") or {}).get("alternative-id") or []:
                    if re.fullmatch(r"S[0-9X]{16}", str(alt), flags=re.IGNORECASE):
                        pii = str(alt).upper()
                        break
        except Exception:
            pass
    return pii


async def build_feed(sync_fresh: bool = True, max_items: int = 240) -> dict:
    cfg_mgr = ConfigManager()
    db = Database()
    qe = QueryEngine(cfg_mgr)
    collector = CollectorService(db, cfg_mgr, qe)

    if sync_fresh:
        await collector.sync_all(scope="all")

    data = db.get_featured_and_latest(days=0, sort="relevant", limit=max_items + 60, offset=0, max_featured=8)
    cfg = cfg_mgr.load_config()

    def _keep_manuscript(p: dict) -> bool:
        return is_acceptable_manuscript(p) and not is_preprint_paper(p)

    featured_raw = deduplicate_papers([x for x in data["featured"] if _keep_manuscript(x)])[:6]
    latest_raw = deduplicate_papers([x for x in data["latest"] if _keep_manuscript(x)])[:max_items]

    # Enrich missing Elsevier/Springer image URLs concurrently for ALL articles
    sem = asyncio.Semaphore(10)

    async def _enrich(client: httpx.AsyncClient, p: dict) -> None:
        if not p.get("image_url"):
            fig = build_deterministic_figure_url(p.get("doi") or "", p.get("url") or "")
            if fig:
                p["image_url"] = fig
        if (p.get("doi") or "").startswith("10.1016/") or "sciencedirect.com" in (p.get("url") or "").lower():
            async with sem:
                pii = await _resolve_elsevier_pii(client, p)
                if pii:
                    p["elsevier_pii"] = pii
                    if not p.get("image_url"):
                        p["image_url"] = f"https://ars.els-cdn.com/content/image/1-s2.0-{pii}-ga1.jpg"

    async with httpx.AsyncClient(timeout=6.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        await asyncio.gather(*[_enrich(client, p) for p in (featured_raw + latest_raw)], return_exceptions=True)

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
            "elsevier_pii": p.get("elsevier_pii") or "",
            "image_url": p.get("image_url") or "",
            "cited_by_count": int(p.get("cited_by_count") or 0),
            "score": round(float(p.get("score") or 0.0), 1),
            "matched_terms": p.get("matched_terms") or [],
            "doc_type": p.get("doc_type") or "article",
        }

    featured = [_pack(p) for p in featured_raw]
    latest = [_pack(p) for p in latest_raw]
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
    with_img = sum(1 for p in payload["latest"] if p.get("image_url"))
    print(f"Exported {len(payload['latest'])} manuscripts ({with_img} with figure URLs) + {len(payload['featured'])} featured")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

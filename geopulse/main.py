"""FastAPI backend, background scheduler, and CLI entry point for GeoPulse."""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .collectors import CollectorService
from .config_manager import CONFIG_DIR, DATA_DIR, REPO_ROOT, ConfigManager
from .db import Database, generate_bibtex
from .query_engine import QueryEngine

STATIC_DIR = Path(__file__).resolve().parent / "static"


class SyncRequest(BaseModel):
    scope: str = "all"


class ManualPaperRequest(BaseModel):
    doi_or_url: str = ""
    title: str = ""
    authors: list[str] = Field(default_factory=list)
    journal: str = ""
    pub_date: str = ""
    url: str = ""
    abstract: str = ""
    user_note: str = ""


class PaperFlagsUpdate(BaseModel):
    is_starred: bool | None = None
    is_dismissed: bool | None = None
    is_read: bool | None = None
    user_note: str | None = None


class PlanCreate(BaseModel):
    title: str
    custom_query: str = ""
    boost_terms: list[str] = Field(default_factory=list)
    enabled: bool = True


class PlanUpdate(BaseModel):
    title: str | None = None
    custom_query: str | None = None
    boost_terms: list[str] | None = None
    enabled: bool | None = None


class ResearcherCreate(BaseModel):
    name: str
    openalex_ids: list[str] = Field(default_factory=list)
    affiliation_hint: str = ""
    earth_science_only: bool = True
    orcid: str = ""
    enabled: bool = True


class ResearcherUpdate(BaseModel):
    name: str | None = None
    openalex_ids: list[str] | None = None
    affiliation_hint: str | None = None
    earth_science_only: bool | None = None
    orcid: str | None = None
    enabled: bool | None = None


class JournalCreate(BaseModel):
    name: str
    short_name: str = ""
    rss_url: str = ""
    issn: str = ""
    openalex_source_id: str = ""
    tier: int = 1
    enabled: bool = True


class JournalUpdate(BaseModel):
    name: str | None = None
    short_name: str | None = None
    rss_url: str | None = None
    issn: str | None = None
    openalex_source_id: str | None = None
    tier: int | None = None
    enabled: bool | None = None


class SettingsUpdate(BaseModel):
    rss_poll_minutes: int | None = None
    api_poll_minutes: int | None = None
    lookback_days: int | None = None
    desktop_notifications: bool | None = None
    notify_min_score: float | None = None
    orcid_id: str | None = None
    use_llm_triage: bool | None = None
    llm_model: str | None = None


class AppState:
    def __init__(self) -> None:
        self.config_manager = ConfigManager()
        self.db = Database()
        self.query_engine = QueryEngine(self.config_manager)
        self.collector = CollectorService(self.db, self.config_manager, self.query_engine)
        self.sync_lock = asyncio.Lock()
        self.is_syncing = False
        self.last_sync_result: dict[str, Any] | None = None


state = AppState()


async def run_sync_safe(scope: str = "all") -> dict[str, Any]:
    if state.sync_lock.locked():
        return {"status": "already_running", "scope": scope}
    async with state.sync_lock:
        state.is_syncing = True
        try:
            res = await state.collector.sync_all(scope=scope)
            state.last_sync_result = res
            return {"status": "completed", **res}
        finally:
            state.is_syncing = False


def _minutes_since_last_sync() -> float:
    last = state.db.get_last_sync()
    if not last or not last.get("synced_at"):
        return 1e9
    try:
        dt = datetime.strptime(last["synced_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        return (datetime.now(timezone.utc) - dt).total_seconds() / 60.0
    except ValueError:
        return 1e9


async def _background_scheduler() -> None:
    """Periodically poll RSS feeds and academic APIs while server is active."""
    rss_elapsed = 0.0
    api_elapsed = 0.0
    tick_seconds = 60.0
    while True:
        await asyncio.sleep(tick_seconds)
        cfg = state.config_manager.load_config()
        settings = cfg.get("settings") or {}
        rss_interval = max(15, int(settings.get("rss_poll_minutes") or 90))
        api_interval = max(30, int(settings.get("api_poll_minutes") or 240))
        rss_elapsed += 1.0
        api_elapsed += 1.0

        if api_elapsed >= api_interval:
            api_elapsed = 0.0
            rss_elapsed = 0.0
            asyncio.create_task(run_sync_safe("all"))
        elif rss_elapsed >= rss_interval:
            rss_elapsed = 0.0
            asyncio.create_task(run_sync_safe("rss"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    counts = state.db.get_tab_counts()
    cfg = state.config_manager.load_config()
    rss_interval = int((cfg.get("settings") or {}).get("rss_poll_minutes") or 90)
    if counts.get("all", 0) == 0 or _minutes_since_last_sync() >= rss_interval:
        asyncio.create_task(run_sync_safe("all"))
    sched_task = asyncio.create_task(_background_scheduler())
    try:
        yield
    finally:
        sched_task.cancel()


app = FastAPI(title="GeoPulse Research Radar", version="0.1.0", lifespan=lifespan)


def _enrich_plan(plan: dict[str, Any]) -> dict[str, Any]:
    compiled = state.query_engine.compile_plan(
        plan_title=plan.get("title") or "",
        custom_query=plan.get("custom_query") or "",
        plan_id=plan.get("id") or "",
    )
    return {
        **plan,
        "compiled": asdict(compiled),
    }


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.svg")
async def serve_favicon() -> FileResponse:
    return FileResponse(REPO_ROOT / "scripts" / "geopulse.svg", media_type="image/svg+xml")


@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    cfg = state.config_manager.load_config()
    return {
        "is_syncing": state.is_syncing,
        "last_sync": state.db.get_last_sync(),
        "counts": state.db.get_tab_counts(),
        "openrouter_key_present": bool(os.environ.get("OPENROUTER_API_KEY", "").strip()),
        "paths": {
            "user_config": str(state.config_manager.user_config_path),
            "synonyms": str(state.config_manager.synonyms_path),
            "database": str(state.db.db_path),
            "data_dir": str(DATA_DIR),
            "config_dir": str(CONFIG_DIR),
        },
        "settings": cfg.get("settings") or {},
    }


@app.post("/api/sync")
async def trigger_sync(req: SyncRequest | None = None) -> dict[str, Any]:
    scope = req.scope if req else "all"
    if state.sync_lock.locked():
        return {"status": "already_running", "scope": scope}
    asyncio.create_task(run_sync_safe(scope))
    return {"status": "started", "scope": scope}


@app.get("/api/papers")
async def list_papers(
    tab: str = Query("for_you"),
    plan_id: str = Query(""),
    researcher_id: str = Query(""),
    journal_id: str = Query(""),
    q: str = Query(""),
    sort: str = Query("score"),
    unread_only: bool = Query(False),
    limit: int = Query(80, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    res = state.db.query_papers(
        tab=tab,
        plan_id=plan_id,
        researcher_id=researcher_id,
        journal_id=journal_id,
        q=q,
        sort=sort,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )
    res["counts"] = state.db.get_tab_counts()
    return res


@app.post("/api/papers/manual")
async def add_manual_paper(req: ManualPaperRequest) -> dict[str, Any]:
    try:
        paper = await state.collector.resolve_manual_paper(
            doi_or_url=req.doi_or_url,
            title=req.title,
            authors=req.authors,
            journal=req.journal,
            pub_date=req.pub_date,
            url=req.url,
            abstract=req.abstract,
            user_note=req.user_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"paper": paper, "counts": state.db.get_tab_counts()}


@app.patch("/api/papers/{canonical_id:path}")
async def update_paper(canonical_id: str, req: PaperFlagsUpdate) -> dict[str, Any]:
    updated = state.db.update_paper_flags(canonical_id, req.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Paper not found")
    return {"paper": updated, "counts": state.db.get_tab_counts()}


@app.delete("/api/papers/{canonical_id:path}")
async def delete_paper(canonical_id: str) -> dict[str, Any]:
    deleted = state.db.delete_paper(canonical_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Paper not found")
    return {"deleted": True, "counts": state.db.get_tab_counts()}


@app.get("/api/bibtex")
async def get_bibtex(
    id: str = Query(""),
    starred: bool = Query(False),
    download: bool = Query(False),
) -> PlainTextResponse:
    if id:
        paper = state.db.get_paper(id)
        if not paper:
            raise HTTPException(status_code=404, detail="Paper not found")
        text = generate_bibtex(paper)
    elif starred:
        text = state.db.export_starred_bibtex()
    else:
        raise HTTPException(status_code=400, detail="Provide id or starred=1")

    headers: dict[str, str] = {}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="geopulse_saved.bib"'
    return PlainTextResponse(content=text, headers=headers)


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    cfg = state.config_manager.load_config()
    return {
        "settings": cfg["settings"],
        "plans": [_enrich_plan(p) for p in cfg["plans"]],
        "researchers": cfg["researchers"],
        "journals": cfg["journals"],
    }


@app.put("/api/config/settings")
async def update_settings(req: SettingsUpdate) -> dict[str, Any]:
    updated = state.config_manager.update_settings(req.model_dump())
    return {"settings": updated}


@app.post("/api/plans")
async def create_plan(req: PlanCreate) -> dict[str, Any]:
    title = req.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Plan title is required")
    plan = state.config_manager.add_item(
        "plans",
        {
            "title": title,
            "enabled": req.enabled,
            "custom_query": req.custom_query.strip(),
            "boost_terms": req.boost_terms,
        },
        id_prefix="plan",
        label_key="title",
    )
    state.collector.rescore_all_papers()
    asyncio.create_task(run_sync_safe("plans"))
    return {"plan": _enrich_plan(plan)}


@app.patch("/api/plans/{plan_id}")
async def update_plan(plan_id: str, req: PlanUpdate) -> dict[str, Any]:
    updated = state.config_manager.update_item("plans", plan_id, req.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Plan not found")
    state.collector.rescore_all_papers()
    if updated.get("enabled", True):
        asyncio.create_task(run_sync_safe("plans"))
    return {"plan": _enrich_plan(updated)}


@app.delete("/api/plans/{plan_id}")
async def delete_plan(plan_id: str) -> dict[str, Any]:
    if not state.config_manager.delete_item("plans", plan_id):
        raise HTTPException(status_code=404, detail="Plan not found")
    state.collector.rescore_all_papers()
    return {"deleted": True}


@app.post("/api/researchers")
async def create_researcher(req: ResearcherCreate) -> dict[str, Any]:
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Researcher name is required")
    res = state.config_manager.add_item(
        "researchers",
        {
            "name": name,
            "openalex_ids": req.openalex_ids,
            "affiliation_hint": req.affiliation_hint.strip(),
            "earth_science_only": req.earth_science_only,
            "orcid": req.orcid.strip(),
            "enabled": req.enabled,
        },
        id_prefix="res",
        label_key="name",
    )
    state.collector.rescore_all_papers()
    asyncio.create_task(run_sync_safe("researchers"))
    return {"researcher": res}


@app.patch("/api/researchers/{res_id}")
async def update_researcher(res_id: str, req: ResearcherUpdate) -> dict[str, Any]:
    updated = state.config_manager.update_item("researchers", res_id, req.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Researcher not found")
    state.collector.rescore_all_papers()
    return {"researcher": updated}


@app.delete("/api/researchers/{res_id}")
async def delete_researcher(res_id: str) -> dict[str, Any]:
    if not state.config_manager.delete_item("researchers", res_id):
        raise HTTPException(status_code=404, detail="Researcher not found")
    state.collector.rescore_all_papers()
    return {"deleted": True}


@app.post("/api/journals")
async def create_journal(req: JournalCreate) -> dict[str, Any]:
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Journal name is required")
    journal = state.config_manager.add_item(
        "journals",
        {
            "name": name,
            "short_name": req.short_name.strip() or name[:18],
            "rss_url": req.rss_url.strip(),
            "issn": req.issn.strip(),
            "openalex_source_id": req.openalex_source_id.strip(),
            "tier": req.tier,
            "enabled": req.enabled,
        },
        id_prefix="j",
        label_key="name",
    )
    state.collector.rescore_all_papers()
    asyncio.create_task(run_sync_safe("journals"))
    return {"journal": journal}


@app.patch("/api/journals/{journal_id}")
async def update_journal(journal_id: str, req: JournalUpdate) -> dict[str, Any]:
    updated = state.config_manager.update_item("journals", journal_id, req.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Journal not found")
    state.collector.rescore_all_papers()
    return {"journal": updated}


@app.delete("/api/journals/{journal_id}")
async def delete_journal(journal_id: str) -> dict[str, Any]:
    if not state.config_manager.delete_item("journals", journal_id):
        raise HTTPException(status_code=404, detail="Journal not found")
    state.collector.rescore_all_papers()
    return {"deleted": True}


@app.get("/api/lookup/authors")
async def lookup_authors(q: str = Query(..., min_length=2)) -> dict[str, Any]:
    results = await state.collector.lookup_authors(q)
    return {"items": results}


@app.get("/api/lookup/journals")
async def lookup_journals(q: str = Query(..., min_length=2)) -> dict[str, Any]:
    results = await state.collector.lookup_journals(q)
    return {"items": results}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def main() -> None:
    parser = argparse.ArgumentParser(description="GeoPulse Research Radar server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--sync-once",
        action="store_true",
        help="Run a full sync once, print summary, and exit",
    )
    parser.add_argument(
        "--open-widget",
        action="store_true",
        help="Open the desktop widget window once the server starts",
    )
    args = parser.parse_args()

    if args.sync_once:
        res = asyncio.run(state.collector.sync_all(scope="all"))
        counts = state.db.get_tab_counts()
        print(
            f"GeoPulse sync finished: fetched={res['fetched']} new={res['new']} "
            f"errors={len(res['errors'])}"
        )
        print(f"Tab counts: {counts}")
        if res["errors"]:
            for err in res["errors"]:
                print(f"  WARN: {err}")
        return

    if args.open_widget:
        launcher = REPO_ROOT / "scripts" / "launch_widget.py"
        if launcher.exists():
            subprocess.Popen(
                [sys.executable, str(launcher), "--no-spawn-server", "--port", str(args.port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="warning",
    )


if __name__ == "__main__":
    main()

"""CLI entry point for ResearchPulse native desktop app and headless sync."""

from __future__ import annotations

import argparse
import asyncio
import sys

from .collectors import CollectorService
from .config_manager import ConfigManager
from .db import Database
from .query_engine import QueryEngine


def run_sync_once() -> int:
    """Execute one headless multi-source sync and print summary counts."""
    cfg_mgr = ConfigManager()
    db = Database()
    try:
        qe = QueryEngine(cfg_mgr)
        collector = CollectorService(db, cfg_mgr, qe)
        res = asyncio.run(collector.sync_all(scope="all"))
        data = db.get_featured_and_latest(days=0, limit=5)
        print(
            f"ResearchPulse sync finished: fetched={res['fetched']} new={res['new']} "
            f"errors={len(res['errors'])}"
        )
        print(
            f"Indexed={data['all_total']} featured={len(data['featured'])} "
            f"saved={data['saved_count']}"
        )
        for err in res["errors"]:
            print(f"  WARN: {err}")
        return 0
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ResearchPulse Scientific Literature Brief")
    parser.add_argument(
        "--sync-once",
        action="store_true",
        help="Run a single headless multi-source sync and exit",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Render desktop GUI, measure cold startup speed, and exit",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start ResearchPulse minimized to the system tray",
    )
    args = parser.parse_args()

    if args.sync_once:
        sys.exit(run_sync_once())

    from .desktop_app import run_desktop_app

    sys.exit(run_desktop_app(start_minimized=args.minimized, smoke_test=args.smoke_test))


if __name__ == "__main__":
    main()

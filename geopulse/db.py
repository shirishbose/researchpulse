"""SQLite persistence, deduplication, and BibTeX export for GeoPulse."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config_manager import DATA_DIR

DEFAULT_DB_PATH = DATA_DIR / "geopulse.db"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonicalize_doi(doi: str | None) -> str:
    """Normalize a DOI string by stripping URL prefixes and lowercasing."""
    if not doi:
        return ""
    cleaned = doi.strip()
    cleaned = re.sub(r"^https?://(dx\.)?doi\.org/", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^doi:\s*", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip().lower()


def make_canonical_id(doi: str | None, title: str) -> str:
    """Build deterministic primary key from normalized DOI or title SHA-1."""
    clean_doi = canonicalize_doi(doi)
    if clean_doi:
        return f"doi:{clean_doi}"
    norm_title = re.sub(r"[^a-z0-9]+", "", (title or "").lower())
    digest = hashlib.sha1(norm_title.encode("utf-8")).hexdigest()[:20]
    return f"title:{digest}"


def _merge_reasons(
    existing: list[dict[str, Any]],
    incoming: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in existing + incoming:
        rtype = str(item.get("type") or "")
        rid = str(item.get("id") or "")
        label = str(item.get("label") or "")
        key = (rtype, rid or label)
        if key not in seen and label:
            seen.add(key)
            entry = {"type": rtype, "label": label}
            if rid:
                entry["id"] = rid
            merged.append(entry)
    return merged


def _merge_str_lists(existing: list[str], incoming: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for item in existing + incoming:
        val = str(item).strip()
        if val and val not in seen:
            seen.add(val)
            merged.append(val)
    return merged


def generate_bibtex(paper: dict[str, Any]) -> str:
    """Format a paper dictionary as a clean BibTeX @article entry."""
    authors = paper.get("authors") or []
    first_author = authors[0] if authors else "Unknown"
    surname = re.sub(r"[^a-zA-Z0-9]", "", first_author.split()[-1]) or "Paper"
    pub_date = paper.get("pub_date") or ""
    year = pub_date[:4] if re.match(r"^\d{4}", pub_date) else "2026"

    title = (paper.get("title") or "Untitled").strip()
    title_words = re.findall(r"[A-Za-z0-9]+", title)
    first_word = next((w for w in title_words if len(w) > 3), title_words[0] if title_words else "work")
    cite_key = f"{surname}{year}{first_word.capitalize()}"

    author_str = " and ".join(authors) if authors else "Unknown"
    journal = (paper.get("journal") or "Preprint").strip()
    doi = canonicalize_doi(paper.get("doi"))
    url = (paper.get("url") or (f"https://doi.org/{doi}" if doi else "")).strip()

    lines = [
        f"@article{{{cite_key},",
        f"  title = {{{title}}},",
        f"  author = {{{author_str}}},",
        f"  journal = {{{journal}}},",
        f"  year = {{{year}}},",
    ]
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    if url:
        lines.append(f"  url = {{{url}}},")
    # Remove trailing comma on last field
    lines[-1] = lines[-1].rstrip(",")
    lines.append("}")
    return "\n".join(lines)


class Database:
    """Thread-safe SQLite database wrapper for papers and sync logs."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS papers (
                    canonical_id TEXT PRIMARY KEY,
                    doi TEXT DEFAULT '',
                    openalex_id TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    authors_json TEXT DEFAULT '[]',
                    author_ids_json TEXT DEFAULT '[]',
                    author_affiliations_json TEXT DEFAULT '[]',
                    journal TEXT DEFAULT '',
                    issn TEXT DEFAULT '',
                    pub_date TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    abstract TEXT DEFAULT '',
                    score REAL DEFAULT 0,
                    match_reasons_json TEXT DEFAULT '[]',
                    matched_terms_json TEXT DEFAULT '[]',
                    llm_note TEXT DEFAULT '',
                    is_starred INTEGER DEFAULT 0,
                    is_dismissed INTEGER DEFAULT 0,
                    is_read INTEGER DEFAULT 0,
                    is_manual INTEGER DEFAULT 0,
                    user_note TEXT DEFAULT '',
                    notified INTEGER DEFAULT 0,
                    first_seen_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_papers_score ON papers(score DESC, pub_date DESC);"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_papers_pub_date ON papers(pub_date DESC);"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    synced_at TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    fetched_count INTEGER DEFAULT 0,
                    new_count INTEGER DEFAULT 0,
                    errors_json TEXT DEFAULT '[]'
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "canonical_id": row["canonical_id"],
            "doi": row["doi"] or "",
            "openalex_id": row["openalex_id"] or "",
            "title": row["title"],
            "authors": json.loads(row["authors_json"] or "[]"),
            "author_ids": json.loads(row["author_ids_json"] or "[]"),
            "author_affiliations": json.loads(row["author_affiliations_json"] or "[]"),
            "journal": row["journal"] or "",
            "issn": row["issn"] or "",
            "pub_date": row["pub_date"] or "",
            "url": row["url"] or "",
            "abstract": row["abstract"] or "",
            "score": float(row["score"] or 0.0),
            "match_reasons": json.loads(row["match_reasons_json"] or "[]"),
            "matched_terms": json.loads(row["matched_terms_json"] or "[]"),
            "llm_note": row["llm_note"] or "",
            "is_starred": bool(row["is_starred"]),
            "is_dismissed": bool(row["is_dismissed"]),
            "is_read": bool(row["is_read"]),
            "is_manual": bool(row["is_manual"]),
            "user_note": row["user_note"] or "",
            "notified": bool(row["notified"]),
            "first_seen_at": row["first_seen_at"],
            "updated_at": row["updated_at"],
        }

    def upsert_paper(self, paper: dict[str, Any]) -> tuple[str, bool]:
        """Insert or merge a paper record while preserving user flags and notes.

        Returns (canonical_id, is_new).
        """
        title = (paper.get("title") or "").strip()
        if not title:
            raise ValueError("Paper title cannot be empty")

        doi = canonicalize_doi(paper.get("doi"))
        cid = paper.get("canonical_id") or make_canonical_id(doi, title)
        now = utc_now_iso()

        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM papers WHERE canonical_id = ?", (cid,)
            ).fetchone()

            if row is None:
                self._conn.execute(
                    """
                    INSERT INTO papers (
                        canonical_id, doi, openalex_id, title,
                        authors_json, author_ids_json, author_affiliations_json,
                        journal, issn, pub_date, url, abstract,
                        score, match_reasons_json, matched_terms_json, llm_note,
                        is_starred, is_dismissed, is_read, is_manual, user_note, notified,
                        first_seen_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cid,
                        doi,
                        paper.get("openalex_id") or "",
                        title,
                        json.dumps(paper.get("authors") or []),
                        json.dumps(paper.get("author_ids") or []),
                        json.dumps(paper.get("author_affiliations") or []),
                        paper.get("journal") or "",
                        paper.get("issn") or "",
                        paper.get("pub_date") or "",
                        paper.get("url") or (f"https://doi.org/{doi}" if doi else ""),
                        paper.get("abstract") or "",
                        float(paper.get("score") or 0.0),
                        json.dumps(paper.get("match_reasons") or []),
                        json.dumps(paper.get("matched_terms") or []),
                        paper.get("llm_note") or "",
                        1 if paper.get("is_starred") else 0,
                        1 if paper.get("is_dismissed") else 0,
                        1 if paper.get("is_read") else 0,
                        1 if paper.get("is_manual") else 0,
                        paper.get("user_note") or "",
                        1 if paper.get("notified") else 0,
                        now,
                        now,
                    ),
                )
                self._conn.commit()
                return cid, True

            existing = self._row_to_dict(row)
            merged_reasons = _merge_reasons(
                existing["match_reasons"], paper.get("match_reasons") or []
            )
            merged_terms = _merge_str_lists(
                existing["matched_terms"], paper.get("matched_terms") or []
            )
            merged_authors = (
                paper.get("authors")
                if len(paper.get("authors") or []) > len(existing["authors"])
                else existing["authors"]
            )
            merged_author_ids = _merge_str_lists(
                existing["author_ids"], paper.get("author_ids") or []
            )
            merged_affs = _merge_str_lists(
                existing["author_affiliations"], paper.get("author_affiliations") or []
            )
            best_abstract = (
                paper.get("abstract")
                if len(paper.get("abstract") or "") > len(existing["abstract"])
                else existing["abstract"]
            )
            best_journal = existing["journal"] or paper.get("journal") or ""
            best_issn = existing["issn"] or paper.get("issn") or ""
            best_date = existing["pub_date"] or paper.get("pub_date") or ""
            if paper.get("pub_date") and len(paper["pub_date"]) > len(best_date):
                best_date = paper["pub_date"]
            best_url = existing["url"] or paper.get("url") or (f"https://doi.org/{doi}" if doi else "")
            best_oal = existing["openalex_id"] or paper.get("openalex_id") or ""
            best_score = max(existing["score"], float(paper.get("score") or 0.0))

            # Preserve user flags and notes
            is_starred = 1 if (existing["is_starred"] or paper.get("is_starred")) else 0
            is_manual = 1 if (existing["is_manual"] or paper.get("is_manual")) else 0
            user_note = existing["user_note"] or paper.get("user_note") or ""
            llm_note = existing["llm_note"] or paper.get("llm_note") or ""

            self._conn.execute(
                """
                UPDATE papers SET
                    doi = ?, openalex_id = ?, authors_json = ?, author_ids_json = ?,
                    author_affiliations_json = ?, journal = ?, issn = ?, pub_date = ?,
                    url = ?, abstract = ?, score = ?, match_reasons_json = ?,
                    matched_terms_json = ?, llm_note = ?, is_starred = ?, is_manual = ?,
                    user_note = ?, updated_at = ?
                WHERE canonical_id = ?
                """,
                (
                    existing["doi"] or doi,
                    best_oal,
                    json.dumps(merged_authors),
                    json.dumps(merged_author_ids),
                    json.dumps(merged_affs),
                    best_journal,
                    best_issn,
                    best_date,
                    best_url,
                    best_abstract,
                    best_score,
                    json.dumps(merged_reasons),
                    json.dumps(merged_terms),
                    llm_note,
                    is_starred,
                    is_manual,
                    user_note,
                    now,
                    cid,
                ),
            )
            self._conn.commit()
            return cid, False

    def get_paper(self, canonical_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM papers WHERE canonical_id = ?", (canonical_id,)
            ).fetchone()
            return self._row_to_dict(row) if row else None

    def update_paper_flags(self, canonical_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        """Update user interaction flags (starred, dismissed, read, user_note, llm_note, notified)."""
        allowed = {
            "is_starred": lambda v: 1 if v else 0,
            "is_dismissed": lambda v: 1 if v else 0,
            "is_read": lambda v: 1 if v else 0,
            "notified": lambda v: 1 if v else 0,
            "user_note": lambda v: str(v),
            "llm_note": lambda v: str(v),
            "score": lambda v: float(v),
            "match_reasons": lambda v: json.dumps(v),
            "matched_terms": lambda v: json.dumps(v),
        }
        col_map = {
            "match_reasons": "match_reasons_json",
            "matched_terms": "matched_terms_json",
        }
        sets: list[str] = []
        params: list[Any] = []
        for k, val in updates.items():
            if k in allowed and val is not None:
                sets.append(f"{col_map.get(k, k)} = ?")
                params.append(allowed[k](val))
        if not sets:
            return self.get_paper(canonical_id)
        sets.append("updated_at = ?")
        params.append(utc_now_iso())
        params.append(canonical_id)

        with self._lock:
            self._conn.execute(
                f"UPDATE papers SET {', '.join(sets)} WHERE canonical_id = ?",
                params,
            )
            self._conn.commit()
            return self.get_paper(canonical_id)

    def delete_paper(self, canonical_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM papers WHERE canonical_id = ?", (canonical_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def _load_all_papers(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM papers").fetchall()
            return [self._row_to_dict(r) for r in rows]

    @staticmethod
    def _matches_tab(
        p: dict[str, Any],
        tab: str,
        plan_id: str = "",
        researcher_id: str = "",
        journal_id: str = "",
    ) -> bool:
        if tab == "dismissed":
            return p["is_dismissed"]
        if p["is_dismissed"]:
            return False

        reasons = p["match_reasons"]
        if tab == "all":
            return True
        if tab == "starred":
            return p["is_starred"] or p["is_manual"]
        if tab == "for_you":
            has_suggested = any(r.get("type") == "suggested" for r in reasons)
            has_strong_signal = p["score"] >= 50 and any(
                r.get("type") in ("plan", "researcher") for r in reasons
            )
            return has_suggested or has_strong_signal
        if tab == "plans":
            if plan_id:
                return any(r.get("type") == "plan" and r.get("id") == plan_id for r in reasons)
            return any(r.get("type") == "plan" for r in reasons)
        if tab == "researchers":
            if researcher_id:
                return any(
                    r.get("type") == "researcher" and r.get("id") == researcher_id
                    for r in reasons
                )
            return any(r.get("type") == "researcher" for r in reasons)
        if tab == "journals":
            if journal_id:
                return any(
                    r.get("type") == "journal" and r.get("id") == journal_id
                    for r in reasons
                )
            return any(r.get("type") == "journal" for r in reasons)
        return True

    def query_papers(
        self,
        tab: str = "for_you",
        plan_id: str = "",
        researcher_id: str = "",
        journal_id: str = "",
        q: str = "",
        sort: str = "score",
        unread_only: bool = False,
        limit: int = 80,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Filter, search, sort, and paginate papers."""
        all_papers = self._load_all_papers()
        q_l = (q or "").strip().lower()

        filtered: list[dict[str, Any]] = []
        for p in all_papers:
            if not self._matches_tab(p, tab, plan_id=plan_id, researcher_id=researcher_id, journal_id=journal_id):
                continue
            if unread_only and p["is_read"]:
                continue
            if q_l:
                haystack = " ".join(
                    [
                        p["title"],
                        p["abstract"],
                        p["journal"],
                        " ".join(p["authors"]),
                        p["doi"],
                        p["user_note"],
                    ]
                ).lower()
                if q_l not in haystack:
                    continue
            filtered.append(p)

        if sort == "date":
            filtered.sort(key=lambda p: (p["pub_date"] or "", p["score"]), reverse=True)
        else:
            filtered.sort(key=lambda p: (p["score"], p["pub_date"] or ""), reverse=True)

        total = len(filtered)
        page = filtered[offset: offset + limit]
        return {"total": total, "items": page}

    def get_tab_counts(self) -> dict[str, int]:
        """Compute counts for all UI navigation tabs."""
        all_papers = self._load_all_papers()
        tabs = ("for_you", "plans", "researchers", "journals", "all", "starred", "dismissed")
        counts = {t: 0 for t in tabs}
        for p in all_papers:
            for t in tabs:
                if self._matches_tab(p, t):
                    counts[t] += 1
        return counts

    def get_seed_papers(self) -> tuple[list[dict[str, Any]], set[str]]:
        """Return positive seed papers and dismissed DOIs for personalized recommendations."""
        all_papers = self._load_all_papers()
        positives: list[dict[str, Any]] = []
        dismissed_dois: set[str] = set()

        for p in all_papers:
            if p["is_dismissed"]:
                if p["doi"]:
                    dismissed_dois.add(p["doi"])
                continue
            if p["is_starred"] or p["is_manual"]:
                positives.append(p)

        # Supplement with top plan papers if user hasn't starred many yet
        if len(positives) < 5:
            plan_candidates = [
                p for p in all_papers
                if not p["is_dismissed"]
                and not (p["is_starred"] or p["is_manual"])
                and any(r.get("type") == "plan" for r in p["match_reasons"])
            ]
            plan_candidates.sort(key=lambda p: (p["score"], p["pub_date"] or ""), reverse=True)
            for c in plan_candidates[: 6 - len(positives)]:
                positives.append(c)

        return positives, dismissed_dois

    def get_unnotified_high_score(self, min_score: float = 65.0) -> list[dict[str, Any]]:
        """Return newly seen, unread, undismissed papers above score threshold."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM papers
                WHERE notified = 0 AND is_dismissed = 0 AND is_read = 0 AND score >= ?
                ORDER BY score DESC, pub_date DESC
                LIMIT 10
                """,
                (min_score,),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def mark_notified(self, canonical_ids: list[str]) -> None:
        if not canonical_ids:
            return
        now = utc_now_iso()
        with self._lock:
            placeholders = ",".join("?" for _ in canonical_ids)
            self._conn.execute(
                f"UPDATE papers SET notified = 1, updated_at = ? WHERE canonical_id IN ({placeholders})",
                [now, *canonical_ids],
            )
            self._conn.commit()

    def log_sync(self, scope: str, fetched_count: int, new_count: int, errors: list[str]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sync_logs (synced_at, scope, fetched_count, new_count, errors_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (utc_now_iso(), scope, fetched_count, new_count, json.dumps(errors)),
            )
            self._conn.commit()

    def get_last_sync(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sync_logs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            return {
                "synced_at": row["synced_at"],
                "scope": row["scope"],
                "fetched_count": row["fetched_count"],
                "new_count": row["new_count"],
                "errors": json.loads(row["errors_json"] or "[]"),
            }

    def export_starred_bibtex(self) -> str:
        all_papers = self._load_all_papers()
        starred = [
            p for p in all_papers
            if not p["is_dismissed"] and (p["is_starred"] or p["is_manual"])
        ]
        starred.sort(key=lambda p: (p["pub_date"] or "", p["title"]), reverse=True)
        return "\n\n".join(generate_bibtex(p) for p in starred)

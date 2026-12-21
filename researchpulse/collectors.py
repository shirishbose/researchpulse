"""Async multi-source academic paper collectors, manual DOI resolver, and suggestions."""

from __future__ import annotations

import asyncio
import html
import re
from collections import Counter
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import feedparser
import httpx

from .config_manager import ConfigManager
from .db import Database, canonicalize_doi, make_canonical_id
from .llm_triage import triage_top_papers
from .notifier import send_desktop_notification
from .openalex import is_enabled as openalex_is_enabled, note_response, with_key
from .query_engine import QueryEngine, sanitize_openalex_query
from .thumbnails import build_deterministic_figure_url, extract_rss_image_url

USER_AGENT = "ResearchPulse/1.0 (mailto:researchpulse@users.noreply.github.com)"
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) ResearchPulse/1.0"
DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", re.IGNORECASE)

ALLOWED_OPENALEX_TYPES = "article|review|book-chapter|preprint"
ALLOWED_CROSSREF_TYPE_FILTERS = (
    "type:journal-article",
    "type:book-chapter",
    "type:posted-content",
    "type:monograph",
)
DISALLOWED_DOC_TYPES: set[str] = {
    "component",
    "dataset",
    "erratum",
    "corrigendum",
    "paratext",
    "peer-review",
    "editorial",
    "letter",
    "grant",
    "report",
    "report-component",
    "reference-entry",
    "proceedings-article",
    "proceedings",
    "other",
    "standard",
}
NON_MANUSCRIPT_TITLE_RE = re.compile(
    r"^(?:"
    r"supplement(?:ary|al)?\b|"
    r"supporting\s+information\b|"
    r"corrigendum\b|"
    r"erratum\b|"
    r"correction(?:\s+to)?\b|"
    r"retraction(?:\s+note)?\b|"
    r"author\s+correction\b|"
    r"publisher\s+correction\b|"
    r"dataset\s+for\b|"
    r"data\s+for\b|"
    r"table\s+s\d+\b|"
    r"figure\s+s\d+\b|"
    r"appendix\s+[a-z0-9]+\b|"
    r"front\s+matter\b|"
    r"back\s+matter\b|"
    r"issue\s+information\b|"
    r"cover\s+image\b|"
    r"editorial\s+board\b|"
    r"reply\s+to\s+comment\b|"
    r"comment\s+on\s+[\"'“]|"
    r"author\s+response\b|"
    r"peer\s+review\b|"
    r"decision\s+letter\b|"
    r"reviewer\s+report\b"
    r")",
    re.IGNORECASE,
)
NON_MANUSCRIPT_JOURNAL_TOKENS: tuple[str, ...] = (
    "figshare",
    "zenodo",
    "dryad",
    "mendeley data",
    "egu general assembly",
    "agu fall meeting",
    "fall meeting abstracts",
    "conference abstracts",
    "goldschmidt abstracts",
    "gsa abstracts",
    "copernicus meetings",
    "abstracts with programs",
    "supplemental material",
    "supporting information",
)
PREPRINT_TOKENS: tuple[str, ...] = (
    "preprint",
    "posted-content",
    "arxiv",
    "essoar",
    "ess open archive",
    "eartharxiv",
    "biorxiv",
    "medrxiv",
    "research square",
    "egusphere",
    "ssrn",
)


def normalize_title_key(title: str) -> str:
    """Return a canonical punctuation-free lowercase title key for strict deduplication."""
    t = clean_html(title or "").lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t


def is_preprint_paper(paper: dict[str, Any]) -> bool:
    doc_type = str(paper.get("doc_type") or "").lower()
    journal = str(paper.get("journal") or "").lower()
    doi = str(paper.get("doi") or "").lower()
    if doc_type in ("preprint", "posted-content"):
        return True
    if any(tok in journal for tok in PREPRINT_TOKENS):
        return True
    if any(tok in doi for tok in ("10.1002/essoar", "10.22541/essoar", "10.31223/", "10.48550/arxiv", "10.5194/egusphere")):
        return True
    return False


def is_acceptable_manuscript(paper: dict[str, Any]) -> bool:
    """Keep published manuscripts, review papers, book chapters, and preprints; drop supplementary/abstract clutter."""
    title = (paper.get("title") or "").strip()
    if len(title) < 8:
        return False
    doc_type = str(paper.get("doc_type") or "").strip().lower()
    if doc_type in DISALLOWED_DOC_TYPES:
        return False
    if NON_MANUSCRIPT_TITLE_RE.search(title):
        return False
    tl = title.lower()
    if "supplementary material" in tl or "supporting information for" in tl or "supplementary data" in tl:
        return False
    journal = str(paper.get("journal") or "").lower()
    if any(tok in journal for tok in NON_MANUSCRIPT_JOURNAL_TOKENS):
        return False
    doi = str(paper.get("doi") or "").lower()
    # Reject Crossref component DOIs like 10.1029/2023jb012345.s01 or /suppinfo
    if re.search(r"(?:\.s\d+|/supp|/suppl|/fig\d+|/table\d+)$", doi):
        return False
    return True


def deduplicate_papers(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate papers by canonical_id and normalized title, keeping the published/richest version."""
    by_key: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    def _quality(p: dict[str, Any]) -> tuple[int, int, int, int]:
        published = 0 if is_preprint_paper(p) else 1
        cites = int(p.get("cited_by_count") or 0)
        has_abs = 1 if len(p.get("abstract") or "") >= 60 else 0
        has_j = 1 if (p.get("journal") or "").strip() else 0
        return (published, cites, has_abs, has_j)

    for p in papers:
        tkey = normalize_title_key(p.get("title") or "")
        cid = p.get("canonical_id") or ""
        key = tkey if len(tkey) >= 16 else (cid or tkey)
        if not key:
            continue
        if key not in by_key:
            by_key[key] = p
            order.append(key)
        else:
            existing = by_key[key]
            if _quality(p) > _quality(existing):
                # Preserve higher citation count or abstract from the discarded duplicate
                if not p.get("abstract") and existing.get("abstract"):
                    p["abstract"] = existing["abstract"]
                if int(existing.get("cited_by_count") or 0) > int(p.get("cited_by_count") or 0):
                    p["cited_by_count"] = existing["cited_by_count"]
                by_key[key] = p
            else:
                if not existing.get("abstract") and p.get("abstract"):
                    existing["abstract"] = p["abstract"]
                if int(p.get("cited_by_count") or 0) > int(existing.get("cited_by_count") or 0):
                    existing["cited_by_count"] = p["cited_by_count"]
    return [by_key[k] for k in order]


def clean_html(raw: str | None) -> str:
    """Strip HTML/XML tags and normalize whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_doi(text: str | None) -> str:
    """Extract and normalize the first DOI from a string or URL."""
    if not text:
        return ""
    m = DOI_RE.search(text)
    if not m:
        return ""
    return canonicalize_doi(m.group(0).rstrip(".,;) ]>\"'"))


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Rebuild plain-text abstract from OpenAlex inverted index representation."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted_index.items():
        if not isinstance(idxs, list):
            continue
        for pos in idxs:
            positions.append((pos, word))
    if not positions:
        return ""
    positions.sort(key=lambda item: item[0])
    return clean_html(" ".join(word for _, word in positions))


def _parse_rss_date(entry: Any) -> str:
    for key in ("published_parsed", "updated_parsed"):
        val = entry.get(key)
        if val and len(val) >= 3:
            try:
                return f"{int(val[0]):04d}-{int(val[1]):02d}-{int(val[2]):02d}"
            except (TypeError, ValueError):
                pass
    for key in ("dc_date", "published", "updated"):
        raw = str(entry.get(key) or "")
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return date.today().isoformat()


def _clean_rss_summary_and_authors(summary: str, authors: list[str]) -> tuple[str, list[str]]:
    """Strip ScienceDirect RSS metadata headers and recover author names when missing."""
    text = (summary or "").strip()
    if re.match(r"^publication\s+date\s*:", text, re.IGNORECASE) and "author(s):" in text.lower():
        m = re.search(r"author\(s\)\s*:\s*(.+)$", text, re.IGNORECASE)
        recovered = authors
        if m and not authors:
            tail = m.group(1).strip()
            # Stop before any appended abstract label if present
            tail = re.split(r"\b(?:abstract|summary)\s*:", tail, maxsplit=1, flags=re.IGNORECASE)[0]
            cand = [a.strip() for a in tail.split(",") if a.strip() and len(a.strip()) <= 60]
            if cand:
                recovered = cand
        abs_m = re.search(r"\b(?:abstract|summary)\s*:\s*(.+)$", text, re.IGNORECASE)
        cleaned_summary = abs_m.group(1).strip() if abs_m else ""
        return cleaned_summary, recovered
    return text, authors


def _parse_rss_authors(entry: Any) -> list[str]:
    if entry.get("authors"):
        names = [clean_html(a.get("name")) for a in entry["authors"] if a.get("name")]
        if names:
            return names
    author_str = clean_html(entry.get("author") or entry.get("dc_creator") or "")
    if not author_str:
        return []
    # Split common comma/semicolon-separated author lists carefully
    if ";" in author_str:
        return [a.strip() for a in author_str.split(";") if a.strip()]
    return [a.strip() for a in author_str.split(",") if a.strip()]


def parse_openalex_work(work: dict[str, Any]) -> dict[str, Any]:
    """Convert an OpenAlex work JSON object to GeoPulse's internal paper schema."""
    title = clean_html(work.get("display_name") or work.get("title") or "")
    doi = extract_doi(work.get("doi") or "")
    oal_id = (work.get("id") or "").split("/")[-1]
    pub_date = (work.get("publication_date") or "")[:10]

    primary_loc = work.get("primary_location") or {}
    source = primary_loc.get("source") or {}
    journal = clean_html(source.get("display_name") or "")
    issn = source.get("issn_l") or ((source.get("issn") or [""])[0] if source.get("issn") else "")

    url = (
        primary_loc.get("landing_page_url")
        or (f"https://doi.org/{doi}" if doi else "")
        or work.get("id")
        or ""
    )

    authors: list[str] = []
    author_ids: list[str] = []
    author_affiliations: list[str] = []
    for au in work.get("authorships") or []:
        author_obj = au.get("author") or {}
        name = clean_html(author_obj.get("display_name") or "")
        if name:
            authors.append(name)
        aid = (author_obj.get("id") or "").split("/")[-1]
        if aid:
            author_ids.append(aid)
        for inst in au.get("institutions") or []:
            iname = inst.get("display_name")
            if iname:
                author_affiliations.append(iname)
        for raw_aff in au.get("raw_affiliation_strings") or []:
            if raw_aff:
                author_affiliations.append(raw_aff)

    abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
    related_works = [
        rw.split("/")[-1] for rw in (work.get("related_works") or []) if rw
    ]
    cited_by_count = int(work.get("cited_by_count") or 0)
    image_url = build_deterministic_figure_url(doi, url)

    return {
        "canonical_id": make_canonical_id(doi, title),
        "doi": doi,
        "openalex_id": oal_id,
        "doc_type": str(work.get("type") or "").strip().lower(),
        "title": title,
        "authors": authors,
        "author_ids": author_ids,
        "author_affiliations": list(dict.fromkeys(author_affiliations)),
        "journal": journal,
        "issn": issn or "",
        "pub_date": pub_date,
        "url": url,
        "abstract": abstract,
        "image_url": image_url,
        "cited_by_count": cited_by_count,
        "related_works": related_works,
        "match_reasons": [],
    }


def parse_crossref_work(item: dict[str, Any]) -> dict[str, Any]:
    """Convert a Crossref message item to GeoPulse's internal paper schema."""
    titles = item.get("title") or []
    title = clean_html(titles[0] if titles else "")
    doi = canonicalize_doi(item.get("DOI") or "")

    authors: list[str] = []
    for a in item.get("author") or []:
        given = (a.get("given") or "").strip()
        family = (a.get("family") or "").strip()
        full = f"{given} {family}".strip() or (a.get("name") or "").strip()
        if full:
            authors.append(full)

    containers = item.get("container-title") or []
    journal = clean_html(containers[0] if containers else "")
    issns = item.get("ISSN") or []
    issn = issns[0] if issns else ""

    pub_date = ""
    for date_field in ("published-online", "published-print", "published", "issued", "created"):
        parts = ((item.get(date_field) or {}).get("date-parts") or [[]])[0]
        if parts and parts[0] is not None:
            try:
                y = int(parts[0])
                m = int(parts[1]) if len(parts) > 1 and parts[1] is not None else 1
                d = int(parts[2]) if len(parts) > 2 and parts[2] is not None else 1
                pub_date = f"{y:04d}-{m:02d}-{d:02d}"
                break
            except (TypeError, ValueError):
                continue

    abstract = clean_html(item.get("abstract") or "")
    url = item.get("URL") or (f"https://doi.org/{doi}" if doi else "")
    cited_by_count = int(item.get("is-referenced-by-count") or 0)
    image_url = build_deterministic_figure_url(doi, url)

    return {
        "canonical_id": make_canonical_id(doi, title),
        "doi": doi,
        "openalex_id": "",
        "doc_type": str(item.get("type") or "").strip().lower(),
        "title": title,
        "authors": authors,
        "author_ids": [],
        "author_affiliations": [],
        "journal": journal,
        "issn": issn,
        "pub_date": pub_date,
        "url": url,
        "abstract": abstract,
        "image_url": image_url,
        "cited_by_count": cited_by_count,
        "related_works": [],
        "match_reasons": [],
    }


def _author_name_matches(target_name: str, candidate_name: str) -> bool:
    t_tokens = re.sub(r"[^a-z0-9\s]", " ", target_name.lower()).split()
    c_tokens = re.sub(r"[^a-z0-9\s]", " ", candidate_name.lower()).split()
    return len(t_tokens) >= 2 and all(t in c_tokens for t in t_tokens)


class CollectorService:
    """Orchestrates multi-source collection, scoring, suggestions, and notifications."""

    def __init__(
        self,
        db: Database,
        config_manager: ConfigManager,
        query_engine: QueryEngine,
    ) -> None:
        self.db = db
        self.config_manager = config_manager
        self.query_engine = query_engine
        self._sem = asyncio.Semaphore(3)

    async def _get_json(self, client: httpx.AsyncClient, url: str) -> dict[str, Any] | None:
        if "api.openalex.org" in url and not openalex_is_enabled():
            return None
        async with self._sem:
            try:
                resp = await client.get(
                    with_key(url),
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                )
                note_response(resp.status_code)
                if resp.status_code == 200:
                    return resp.json()
            except Exception:
                return None
        return None

    async def _get_text(self, client: httpx.AsyncClient, url: str) -> str | None:
        async with self._sem:
            try:
                resp = await client.get(
                    url,
                    headers={
                        "User-Agent": BROWSER_UA,
                        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
                    },
                )
                if resp.status_code == 200:
                    return resp.text
            except Exception:
                return None
        return None

    @staticmethod
    def _field_filter_prefix(cfg: dict[str, Any]) -> str:
        scope = str((cfg.get("settings") or {}).get("field_scope") or "19").strip().lower()
        if scope and scope != "all" and scope.isdigit():
            return f"primary_topic.field.id:{scope},"
        return ""

    async def _fetch_single_journal(
        self,
        client: httpx.AsyncClient,
        journal: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], str | None]:
        rss_url = (journal.get("rss_url") or "").strip()
        j_name = journal.get("name") or journal.get("short_name") or "Journal"
        j_issn = (journal.get("issn") or "").strip()
        oal_src = (journal.get("openalex_source_id") or "").strip()

        papers: list[dict[str, Any]] = []
        if rss_url:
            xml_text = await self._get_text(client, rss_url)
            if xml_text:
                parsed = feedparser.parse(xml_text)
                for entry in (parsed.entries or [])[:30]:
                    title = clean_html(entry.get("title") or "")
                    if not title:
                        continue
                    link = (entry.get("link") or "").strip()
                    raw_desc = str(
                        entry.get("summary") or entry.get("description") or ""
                    )
                    if not raw_desc and entry.get("content"):
                        raw_desc = str((entry["content"][0] or {}).get("value") or "")
                    raw_summary = clean_html(raw_desc)
                    rss_authors = _parse_rss_authors(entry)
                    summary, rss_authors = _clean_rss_summary_and_authors(raw_summary, rss_authors)
                    doi = (
                        extract_doi(str(entry.get("prism_doi") or ""))
                        or extract_doi(str(entry.get("dc_identifier") or ""))
                        or extract_doi(link)
                        or extract_doi(str(entry.get("id") or ""))
                        or extract_doi(raw_summary)
                    )
                    img_url = extract_rss_image_url(entry, raw_desc) or build_deterministic_figure_url(doi, link)
                    papers.append(
                        {
                            "canonical_id": make_canonical_id(doi, title),
                            "doi": doi,
                            "openalex_id": "",
                            "title": title,
                            "authors": rss_authors,
                            "author_ids": [],
                            "author_affiliations": [],
                            "journal": j_name,
                            "issn": j_issn,
                            "pub_date": _parse_rss_date(entry),
                            "url": link or (f"https://doi.org/{doi}" if doi else ""),
                            "abstract": summary,
                            "image_url": img_url,
                            "cited_by_count": 0,
                            "related_works": [],
                            "match_reasons": [],
                        }
                    )
                if papers:
                    return papers, None

        # Fallback or OpenAlex-polled journal (with Crossref ISSN fallback when OpenAlex is disabled/unavailable)
        if openalex_is_enabled() and (oal_src or j_issn):
            filt = f"primary_location.source.id:{oal_src}" if oal_src else f"primary_location.source.issn:{j_issn}"
            url = f"https://api.openalex.org/works?filter={filt}&sort=publication_date:desc&per-page=20"
            data = await self._get_json(client, url)
            if data:
                for w in data.get("results") or []:
                    p = parse_openalex_work(w)
                    if p["title"]:
                        if not p["journal"]:
                            p["journal"] = j_name
                        if not p["issn"] and j_issn:
                            p["issn"] = j_issn
                        papers.append(p)
                if papers:
                    return papers, None

        if j_issn:
            cr_url = f"https://api.crossref.org/works?filter=issn:{quote(j_issn, safe='')}&sort=published&order=desc&rows=20"
            cr_data = await self._get_json(client, cr_url)
            if cr_data:
                for item in (cr_data.get("message") or {}).get("items") or []:
                    p = parse_crossref_work(item)
                    if p["title"]:
                        if not p["journal"]:
                            p["journal"] = j_name
                        if not p["issn"]:
                            p["issn"] = j_issn
                        papers.append(p)
                if papers:
                    return papers, None

        return [], f"Journal {j_name}: fetch error"

    async def _fetch_single_plan(
        self,
        client: httpx.AsyncClient,
        plan: dict[str, Any],
        field_prefix: str = "primary_topic.field.id:19,",
    ) -> tuple[list[dict[str, Any]], str | None]:
        compiled = self.query_engine.compile_plan(
            plan_title=plan.get("title") or "",
            custom_query=plan.get("custom_query") or "",
            plan_id=plan.get("id") or "",
        )
        q_encoded = quote(compiled.openalex_boolean, safe="")
        since_year = max(2020, date.today().year - 2)
        cr_since = (date.today() - timedelta(days=90)).isoformat()

        oal_recent_url = (
            "https://api.openalex.org/works"
            f"?filter={field_prefix}type:article|preprint,title_and_abstract.search:{q_encoded}"
            "&sort=publication_date:desc&per-page=25"
        )
        oal_rel_url = (
            "https://api.openalex.org/works"
            f"?filter={field_prefix}type:article|preprint,from_publication_date:{since_year}-01-01,"
            f"title_and_abstract.search:{q_encoded}"
            "&sort=relevance_score:desc&per-page=15"
        )
        cr_url = (
            "https://api.crossref.org/works"
            f"?query.bibliographic={quote(compiled.crossref_query, safe='')}"
            f"&filter=from-pub-date:{cr_since}&sort=published&order=desc&rows=12"
        )

        recent_res, rel_res, cr_res = await asyncio.gather(
            self._get_json(client, oal_recent_url),
            self._get_json(client, oal_rel_url),
            self._get_json(client, cr_url),
        )

        papers: list[dict[str, Any]] = []
        err: str | None = None
        if recent_res is None and rel_res is None and cr_res is None:
            err = f"Plan '{plan.get('title')}': all upstream APIs unreachable"

        for data in (recent_res, rel_res):
            if not data:
                continue
            for w in data.get("results") or []:
                p = parse_openalex_work(w)
                if p["title"]:
                    papers.append(p)

        if cr_res:
            for item in (cr_res.get("message") or {}).get("items") or []:
                p = parse_crossref_work(item)
                if not p["title"]:
                    continue
                ok, _, _, _ = self.query_engine.matches_plan(
                    p["title"], p["abstract"], compiled
                )
                if ok:
                    papers.append(p)

        return papers, err

    async def _fetch_single_researcher(
        self,
        client: httpx.AsyncClient,
        res: dict[str, Any],
        field_prefix: str = "primary_topic.field.id:19,",
    ) -> tuple[list[dict[str, Any]], str | None]:
        res_id = res.get("id") or ""
        name = (res.get("name") or "").strip()
        oal_ids = [i.split("/")[-1] for i in (res.get("openalex_ids") or []) if i]
        aff_hint = (res.get("affiliation_hint") or "").strip().lower()
        orcid = (res.get("orcid") or "").strip()
        earth_only = bool(res.get("earth_science_only", True))

        papers: list[dict[str, Any]] = []

        if oal_ids:
            ids_filter = "|".join(oal_ids)
            filt = f"authorships.author.id:{ids_filter}"
            if earth_only and field_prefix:
                filt = f"{field_prefix}{filt}"
            url = f"https://api.openalex.org/works?filter={filt}&sort=publication_date:desc&per-page=20"
            data = await self._get_json(client, url)
            if data:
                for w in data.get("results") or []:
                    p = parse_openalex_work(w)
                    if p["title"]:
                        p["match_reasons"].append(
                            {"type": "researcher", "id": res_id, "label": name}
                        )
                        papers.append(p)
        elif name:
            safe_name = sanitize_openalex_query(name)
            filt = f"{field_prefix}raw_author_name.search:{quote(safe_name, safe='')}"
            url = f"https://api.openalex.org/works?filter={filt}&sort=publication_date:desc&per-page=25"
            data = await self._get_json(client, url)
            if data:
                for w in data.get("results") or []:
                    matched_entry = False
                    for au in w.get("authorships") or []:
                        cand_name = (au.get("author") or {}).get("display_name") or ""
                        if not _author_name_matches(name, cand_name):
                            continue
                        if not aff_hint:
                            matched_entry = True
                            break
                        affs = [
                            (i.get("display_name") or "").lower()
                            for i in (au.get("institutions") or [])
                        ] + [
                            str(s).lower()
                            for s in (au.get("raw_affiliation_strings") or [])
                        ]
                        if any(aff_hint in a for a in affs):
                            matched_entry = True
                            break
                    if matched_entry:
                        p = parse_openalex_work(w)
                        if p["title"]:
                            p["match_reasons"].append(
                                {"type": "researcher", "id": res_id, "label": name}
                            )
                            papers.append(p)

        if orcid:
            orcid_works = await self._fetch_orcid_works(client, orcid, limit=10)
            for p in orcid_works:
                p["match_reasons"].append(
                    {"type": "researcher", "id": res_id, "label": name or orcid}
                )
                papers.append(p)

        return papers, None

    async def _fetch_orcid_works(
        self,
        client: httpx.AsyncClient,
        orcid_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        clean_orcid = orcid_id.strip().split("/")[-1]
        if not clean_orcid:
            return []
        url = f"https://pub.orcid.org/v3.0/{clean_orcid}/works"
        data = await self._get_json(client, url)
        if not data:
            return []
        papers: list[dict[str, Any]] = []
        for grp in (data.get("group") or [])[:limit]:
            summaries = grp.get("work-summary") or []
            if not summaries:
                continue
            ws = summaries[0]
            title = clean_html(((ws.get("title") or {}).get("title") or {}).get("value") or "")
            if not title:
                continue
            doi = ""
            for ext in (ws.get("external-ids") or {}).get("external-id") or []:
                if (ext.get("external-id-type") or "").lower() == "doi":
                    doi = canonicalize_doi(ext.get("external-id-value") or "")
                    break
            pub = ws.get("publication-date") or {}
            y = ((pub.get("year") or {}).get("value")) or ""
            m = ((pub.get("month") or {}).get("value")) or "01"
            d = ((pub.get("day") or {}).get("value")) or "01"
            pub_date = f"{y}-{m.zfill(2)}-{d.zfill(2)}" if y else ""
            journal = clean_html((ws.get("journal-title") or {}).get("value") or "")
            papers.append(
                {
                    "canonical_id": make_canonical_id(doi, title),
                    "doi": doi,
                    "openalex_id": "",
                    "title": title,
                    "authors": [],
                    "author_ids": [],
                    "author_affiliations": [],
                    "journal": journal,
                    "issn": "",
                    "pub_date": pub_date,
                    "url": f"https://doi.org/{doi}" if doi else "",
                    "abstract": "",
                    "related_works": [],
                    "match_reasons": [],
                }
            )
        return papers

    async def _fetch_suggestions(
        self,
        client: httpx.AsyncClient,
        cfg: dict[str, Any],
        extra_related_ids: list[str],
    ) -> list[dict[str, Any]]:
        """Build personalized suggestions via OpenAlex co-citation graph + best-effort S2."""
        positives, dismissed_dois = self.db.get_seed_papers()
        related_counter: Counter[str] = Counter(extra_related_ids)
        seed_dois: list[str] = []

        for p in positives:
            if p.get("doi"):
                seed_dois.append(p["doi"])
        # Optionally seed from user's own ORCID profile
        user_orcid = (cfg.get("settings") or {}).get("orcid_id") or ""
        if user_orcid:
            orcid_works = await self._fetch_orcid_works(client, user_orcid, limit=5)
            for ow in orcid_works:
                if ow.get("doi"):
                    seed_dois.append(ow["doi"])

        # Resolve OpenAlex related_works for up to 5 seed DOIs
        resolve_tasks = [
            self._get_json(client, f"https://api.openalex.org/works/https://doi.org/{quote(d, safe='/')}")
            for d in list(dict.fromkeys(seed_dois))[:5]
        ]
        if resolve_tasks:
            resolved = await asyncio.gather(*resolve_tasks)
            for w in resolved:
                if not w:
                    continue
                for rw in w.get("related_works") or []:
                    related_counter[rw.split("/")[-1]] += 2

        suggestions: list[dict[str, Any]] = []
        top_related_ids = [wid for wid, _ in related_counter.most_common(25) if wid.startswith("W")]
        if top_related_ids:
            since_year = max(2020, date.today().year - 2)
            ids_str = "|".join(top_related_ids)
            field_prefix = self._field_filter_prefix(cfg)
            url = (
                "https://api.openalex.org/works"
                f"?filter=openalex:{ids_str},{field_prefix}"
                f"from_publication_date:{since_year}-01-01&per-page=25"
            )
            data = await self._get_json(client, url)
            if data:
                for w in data.get("results") or []:
                    p = parse_openalex_work(w)
                    if p["title"]:
                        p["match_reasons"].append(
                            {"type": "suggested", "label": "Related to Your Work"}
                        )
                        suggestions.append(p)

        # Best-effort Semantic Scholar recommendations (4s timeout, silent on HTTP 429)
        if seed_dois:
            try:
                async with httpx.AsyncClient(timeout=4.0) as s2_client:
                    resp = await s2_client.post(
                        "https://api.semanticscholar.org/recommendations/v1/papers/"
                        "?fields=title,abstract,url,year,venue,publicationDate,authors,externalIds&limit=12",
                        json={
                            "positivePaperIds": [f"DOI:{d}" for d in seed_dois[:5]],
                            "negativePaperIds": [f"DOI:{d}" for d in list(dismissed_dois)[:5]],
                        },
                        headers={"User-Agent": USER_AGENT},
                    )
                    if resp.status_code == 200:
                        for item in (resp.json().get("recommendedPapers") or []):
                            title = clean_html(item.get("title") or "")
                            if not title:
                                continue
                            ext = item.get("externalIds") or {}
                            doi = canonicalize_doi(ext.get("DOI") or "")
                            pub_date = (item.get("publicationDate") or "")[:10]
                            if not pub_date and item.get("year"):
                                pub_date = f"{item['year']}-01-01"
                            suggestions.append(
                                {
                                    "canonical_id": make_canonical_id(doi, title),
                                    "doi": doi,
                                    "openalex_id": "",
                                    "title": title,
                                    "authors": [a.get("name") for a in (item.get("authors") or []) if a.get("name")],
                                    "author_ids": [],
                                    "author_affiliations": [],
                                    "journal": clean_html(item.get("venue") or ""),
                                    "issn": "",
                                    "pub_date": pub_date,
                                    "url": item.get("url") or (f"https://doi.org/{doi}" if doi else ""),
                                    "abstract": clean_html(item.get("abstract") or ""),
                                    "related_works": [],
                                    "match_reasons": [{"type": "suggested", "label": "S2 Recommended"}],
                                }
                            )
            except Exception:
                pass

        return suggestions

    def _compute_seed_keywords(self) -> set[str]:
        positives, _ = self.db.get_seed_papers()
        kws: set[str] = set()
        for p in positives:
            kws |= self.query_engine.extract_domain_keywords(
                f"{p.get('title', '')}\n{p.get('abstract', '')}"
            )
        return kws

    async def sync_all(self, scope: str = "all") -> dict[str, Any]:
        """Run multi-source fetch, score papers, merge into SQLite, and notify."""
        cfg = self.config_manager.load_config()
        plans = [p for p in cfg.get("plans", []) if p.get("enabled", True)]
        researchers = [r for r in cfg.get("researchers", []) if r.get("enabled", True)]
        journals = [j for j in cfg.get("journals", []) if j.get("enabled", True)]
        settings = cfg.get("settings", {})

        collected: list[dict[str, Any]] = []
        errors: list[str] = []
        extra_related: list[str] = []

        field_prefix = self._field_filter_prefix(cfg)

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            tasks: list[asyncio.Future[Any]] = []
            if scope in ("all", "journals", "rss"):
                for j in journals:
                    if scope == "rss" and not j.get("rss_url"):
                        continue
                    tasks.append(self._fetch_single_journal(client, j))
            if scope in ("all", "plans"):
                for p in plans:
                    tasks.append(self._fetch_single_plan(client, p, field_prefix=field_prefix))
            if scope in ("all", "researchers"):
                for r in researchers:
                    tasks.append(self._fetch_single_researcher(client, r, field_prefix=field_prefix))

            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for res in results:
                    if isinstance(res, Exception):
                        errors.append(str(res))
                        continue
                    batch, err = res
                    if err:
                        errors.append(err)
                    for item in batch:
                        if item.get("related_works") and any(
                            r.get("type") in ("plan", "researcher")
                            for r in item.get("match_reasons") or []
                        ):
                            extra_related.extend(item["related_works"][:4])
                        collected.append(item)

            # Suggestions pass
            if scope in ("all", "suggestions", "plans"):
                sugg_items = await self._fetch_suggestions(client, cfg, extra_related)
                collected.extend(sugg_items)

        seed_keywords = self._compute_seed_keywords()
        existing_cids = {
            p["canonical_id"] for p in self.db.query_papers(tab="all", limit=10000)["items"]
        }

        for item in collected:
            score, reasons, matched_terms = self.query_engine.score_paper(
                paper=item,
                plans=plans,
                researchers=researchers,
                journals=journals,
                seed_keywords=seed_keywords,
            )
            item["score"] = score
            item["match_reasons"] = reasons
            item["matched_terms"] = matched_terms

        cids, new_count = self.db.upsert_papers_batch(collected)
        high_score_new: list[dict[str, Any]] = []
        seen_new: set[str] = set()
        for cid, item in zip(cids, collected):
            if cid not in existing_cids and cid not in seen_new and item["score"] >= 55.0:
                seen_new.add(cid)
                saved = self.db.get_paper(cid)
                if saved:
                    high_score_new.append(saved)

        # Optional LLM triage
        if settings.get("use_llm_triage") and high_score_new:
            high_score_new.sort(key=lambda p: p["score"], reverse=True)
            notes = await triage_top_papers(
                high_score_new,
                plans=plans,
                model=settings.get("llm_model") or "google/gemini-2.5-flash",
            )
            for cid, note in notes.items():
                self.db.update_paper_flags(cid, {"llm_note": note})

        # Desktop notifications for newly discovered high-score papers
        min_notify = float(settings.get("notify_min_score") or 65.0)
        if settings.get("desktop_notifications", True) and new_count > 0:
            to_notify = self.db.get_unnotified_high_score(min_score=min_notify)
            if to_notify:
                send_desktop_notification(to_notify)
                self.db.mark_notified([p["canonical_id"] for p in to_notify])

        self.db.log_sync(scope=scope, fetched_count=len(collected), new_count=new_count, errors=errors)
        return {
            "scope": scope,
            "fetched": len(collected),
            "new": new_count,
            "errors": errors,
        }

    def rescore_all_papers(self) -> int:
        """Re-score every paper in SQLite in a single transaction after config changes."""
        cfg = self.config_manager.load_config()
        plans = [p for p in cfg.get("plans", []) if p.get("enabled", True)]
        researchers = [r for r in cfg.get("researchers", []) if r.get("enabled", True)]
        journals = [j for j in cfg.get("journals", []) if j.get("enabled", True)]
        seed_keywords = self._compute_seed_keywords()

        all_rows = self.db.query_papers(tab="all", limit=10000)["items"]
        batch_updates: list[tuple[str, float, list[dict[str, Any]], list[str]]] = []
        for p in all_rows:
            score, reasons, terms = self.query_engine.score_paper(
                paper=p,
                plans=plans,
                researchers=researchers,
                journals=journals,
                seed_keywords=seed_keywords,
            )
            batch_updates.append((p["canonical_id"], score, reasons, terms))
        return self.db.batch_update_scores(batch_updates)

    async def resolve_manual_paper(
        self,
        doi_or_url: str = "",
        title: str = "",
        authors: list[str] | None = None,
        journal: str = "",
        pub_date: str = "",
        url: str = "",
        abstract: str = "",
        user_note: str = "",
    ) -> dict[str, Any]:
        """Resolve metadata from DOI/URL/arXiv if provided, or store manual entry."""
        raw = (doi_or_url or "").strip()
        doi = extract_doi(raw)
        arxiv_m = ARXIV_RE.search(raw) if raw else None

        paper: dict[str, Any] | None = None
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            if doi:
                oal = await self._get_json(
                    client, f"https://api.openalex.org/works/https://doi.org/{quote(doi, safe='/')}"
                )
                if oal and oal.get("title"):
                    paper = parse_openalex_work(oal)
                else:
                    cr = await self._get_json(
                        client, f"https://api.crossref.org/works/{quote(doi, safe='/')}"
                    )
                    if cr and (cr.get("message") or {}).get("title"):
                        paper = parse_crossref_work(cr["message"])
            elif arxiv_m:
                aid = arxiv_m.group(1)
                xml_text = await self._get_text(
                    client, f"https://export.arxiv.org/api/query?id_list={aid}"
                )
                if xml_text:
                    parsed = feedparser.parse(xml_text)
                    if parsed.entries:
                        entry = parsed.entries[0]
                        paper = {
                            "doi": "",
                            "openalex_id": "",
                            "title": clean_html(entry.get("title") or ""),
                            "authors": _parse_rss_authors(entry),
                            "author_ids": [],
                            "author_affiliations": [],
                            "journal": "arXiv",
                            "issn": "",
                            "pub_date": _parse_rss_date(entry),
                            "url": entry.get("link") or raw,
                            "abstract": clean_html(entry.get("summary") or ""),
                            "related_works": [],
                            "match_reasons": [],
                        }

        if paper is None:
            final_title = clean_html(title)
            if not final_title:
                raise ValueError("Could not resolve DOI/URL and no manual title was provided.")
            paper = {
                "doi": doi,
                "openalex_id": "",
                "title": final_title,
                "authors": authors or [],
                "author_ids": [],
                "author_affiliations": [],
                "journal": clean_html(journal) or "Manual Entry",
                "issn": "",
                "pub_date": pub_date or date.today().isoformat(),
                "url": url or raw or (f"https://doi.org/{doi}" if doi else ""),
                "abstract": clean_html(abstract),
                "related_works": [],
                "match_reasons": [],
            }
        else:
            if title.strip():
                paper["title"] = clean_html(title)
            if authors:
                paper["authors"] = authors
            if journal.strip():
                paper["journal"] = clean_html(journal)
            if pub_date.strip():
                paper["pub_date"] = pub_date.strip()
            if url.strip():
                paper["url"] = url.strip()
            if abstract.strip():
                paper["abstract"] = clean_html(abstract)

        paper["is_manual"] = True
        paper["is_starred"] = True
        if user_note.strip():
            paper["user_note"] = user_note.strip()

        cfg = self.config_manager.load_config()
        score, reasons, terms = self.query_engine.score_paper(
            paper=paper,
            plans=[p for p in cfg.get("plans", []) if p.get("enabled", True)],
            researchers=[r for r in cfg.get("researchers", []) if r.get("enabled", True)],
            journals=[j for j in cfg.get("journals", []) if j.get("enabled", True)],
            seed_keywords=self._compute_seed_keywords(),
        )
        paper["score"] = max(score, 70.0)
        paper["match_reasons"] = reasons
        paper["matched_terms"] = terms

        cid, _ = self.db.upsert_paper(paper)
        saved = self.db.get_paper(cid)
        assert saved is not None
        return saved

    async def lookup_authors(self, query: str) -> list[dict[str, Any]]:
        """Search OpenAlex authors and group split IDs with matching name + institution."""
        q = (query or "").strip()
        if not q:
            return []
        url = f"https://api.openalex.org/authors?search={quote(q, safe='')}&per-page=12"
        async with httpx.AsyncClient(timeout=10.0) as client:
            data = await self._get_json(client, url)
        if not data:
            return []

        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for a in data.get("results") or []:
            name = (a.get("display_name") or "").strip()
            aid = (a.get("id") or "").split("/")[-1]
            insts = [i.get("display_name") for i in (a.get("last_known_institutions") or []) if i.get("display_name")]
            aff = insts[0] if insts else ""
            key = (name.lower(), aff.lower())
            if key not in grouped:
                grouped[key] = {
                    "name": name,
                    "openalex_ids": [aid] if aid else [],
                    "affiliation_hint": aff,
                    "works_count": int(a.get("works_count") or 0),
                    "cited_by_count": int(a.get("cited_by_count") or 0),
                    "orcid": (a.get("orcid") or "").split("/")[-1],
                }
            else:
                if aid and aid not in grouped[key]["openalex_ids"]:
                    grouped[key]["openalex_ids"].append(aid)
                grouped[key]["works_count"] += int(a.get("works_count") or 0)
                grouped[key]["cited_by_count"] += int(a.get("cited_by_count") or 0)
        return list(grouped.values())[:8]

    async def lookup_journals(self, query: str) -> list[dict[str, Any]]:
        """Search OpenAlex journal sources by name or ISSN."""
        q = (query or "").strip()
        if not q:
            return []
        url = f"https://api.openalex.org/sources?search={quote(q, safe='')}&filter=type:journal&per-page=10"
        async with httpx.AsyncClient(timeout=10.0) as client:
            data = await self._get_json(client, url)
        if not data:
            return []

        items: list[dict[str, Any]] = []
        for s in data.get("results") or []:
            sid = (s.get("id") or "").split("/")[-1]
            issn = s.get("issn_l") or ((s.get("issn") or [""])[0] if s.get("issn") else "")
            items.append(
                {
                    "name": s.get("display_name") or "",
                    "openalex_source_id": sid,
                    "issn": issn or "",
                    "publisher": s.get("host_organization_name") or "",
                    "works_count": int(s.get("works_count") or 0),
                }
            )
        return items

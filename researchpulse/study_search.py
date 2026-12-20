"""Dedicated live academic literature search with typo correction and cross-source fallback."""

from __future__ import annotations

import asyncio
import difflib
import re
from typing import Any
from urllib.parse import quote, quote_plus

import httpx

from .collectors import USER_AGENT, parse_crossref_work, parse_openalex_work
from .openalex import BUDGET_MESSAGE, note_response, recently_rate_limited, with_key
from .query_engine import QueryEngine, sanitize_openalex_query

STUDY_VOCABULARY: set[str] = {
    # Regions & tectonic domains
    "myanmar", "burma", "arunachal", "tibet", "tibetan", "himalaya", "himalayan",
    "assam", "shillong", "sikkim", "bhutan", "nepal", "ladakh", "kashmir",
    "pamir", "karakoram", "kunlun", "qilian", "qiantang", "qiangtang", "lhasa",
    "yunnan", "sichuan", "tarim", "ordos", "sunda", "java", "sumatra", "andaman",
    "nicobar", "bengal", "ganga", "brahmaputra", "indus", "yarlung", "tsangpo",
    "zagros", "makran", "anatolia", "anatolian", "aegean", "hellenic", "alps",
    "alpine", "apennines", "carpathians", "andes", "andean", "cascadia", "alaska",
    "aleutian", "japan", "kuril", "mariana", "tonga", "kermadec", "taiwan",
    "ryukyu", "philippine", "sulawesi", "banda", "eastern", "western", "northern",
    "southern", "central", "northeastern", "southeastern", "northwestern",
    "southwestern", "india", "indian", "eurasia", "eurasian", "asian", "pacific",
    # Solid-earth geophysics & geology terms
    "crust", "crustal", "mantle", "lithosphere", "lithospheric", "asthenosphere",
    "asthenospheric", "subduction", "subducting", "subducted", "collision",
    "collisional", "orogen", "orogeny", "orogenic", "plateau", "terrane", "suture",
    "thickening", "thickened", "thinning", "delamination", "dripping", "slab",
    "tearing", "breakoff", "window", "fragmentation", "roll-back", "rollback",
    "underthrusting", "extrusion", "channel", "accretion", "accretionary",
    "attenuation", "anisotropy", "anisotropic", "splitting", "tomography",
    "tomographic", "receiver", "function", "functions", "dispersion", "rayleigh",
    "love", "ambient", "noise", "coda", "waveform", "inversion", "velocity",
    "seismic", "seismicity", "seismology", "earthquake", "earthquakes", "focal",
    "mechanism", "hypocenter", "fault", "faulting", "thrust", "strike-slip",
    "normal", "deformation", "strain", "stress", "rheology", "rheological",
    "viscosity", "viscoelastic", "geodynamic", "geodynamics", "thermo-mechanical",
    "thermomechanical", "numerical", "modeling", "modelling", "evolution",
    "structure", "imaging", "imaged", "moho", "depth", "discontinuity",
    "transition", "zone", "plume", "magmatism", "magmatic", "volcanism",
    "volcanic", "metamorphic", "metamorphism", "exhumation", "uplift", "erosion",
    "exhumed", "zircon", "geochronology", "geochemistry", "isotope", "isotopes",
    "gravity", "bouguer", "isostasy", "isostatic", "heat", "thermal", "flux",
    "paleomagnetism", "magnetotelluric", "conductivity", "partial", "melt",
    "evidence", "evidences", "constraints", "insights", "implications",
    # Multi-field scientific terms
    "climate", "monsoon", "glacier", "glacial", "permafrost", "carbon", "ocean",
    "oceanic", "continental", "atmosphere", "atmospheric", "aerosol", "precipitation",
    "flooding", "hazard", "hazards", "landslide", "tsunami", "machine", "learning",
    "neural", "network", "networks", "quantum", "genome", "protein", "catalyst",
    "battery", "material", "materials", "synthesis", "spectroscopy", "microscopy",
    "dynamics", "transport", "energy", "radiation", "sensor", "satellite", "radar",
}

PROPER_NOUNS: set[str] = {
    "myanmar", "burma", "arunachal", "tibet", "himalaya", "assam", "shillong",
    "sikkim", "bhutan", "nepal", "ladakh", "kashmir", "pamir", "karakoram",
    "kunlun", "qilian", "qiantang", "qiangtang", "lhasa", "yunnan", "sichuan",
    "tarim", "ordos", "sunda", "java", "sumatra", "andaman", "nicobar", "bengal",
    "ganga", "brahmaputra", "indus", "yarlung", "tsangpo", "zagros", "makran",
    "anatolia", "aegean", "hellenic", "alps", "apennines", "carpathians",
    "andes", "cascadia", "alaska", "japan", "taiwan", "ryukyu", "sulawesi",
    "banda", "india", "eurasia", "pacific",
}
TOKEN_WORD_RE = re.compile(r"[A-Za-z0-9\-]+")


def normalize_study_query(raw_query: str) -> tuple[str, bool]:
    """Correct common typos against scientific/geographic terms while keeping valid text."""
    text = re.sub(r"\s+", " ", (raw_query or "").strip())
    if not text:
        return "", False

    corrected = False
    out_parts: list[str] = []
    for tok in text.split(" "):
        m = re.match(r"^([^A-Za-z0-9]*)([A-Za-z0-9\-]+)([^A-Za-z0-9]*)$", tok)
        if not m:
            out_parts.append(tok)
            continue
        prefix, core, suffix = m.groups()
        core_l = core.lower()
        if core.isalpha() and len(core) >= 5 and core_l not in STUDY_VOCABULARY:
            matches = difflib.get_close_matches(core_l, STUDY_VOCABULARY, n=1, cutoff=0.83)
            if matches:
                replacement = matches[0]
                if replacement in PROPER_NOUNS or core[0].isupper():
                    replacement = replacement.capitalize()
                out_parts.append(f"{prefix}{replacement}{suffix}")
                corrected = True
                continue
        if core_l in PROPER_NOUNS:
            out_parts.append(f"{prefix}{core_l.capitalize()}{suffix}")
            continue
        out_parts.append(tok)

    return " ".join(out_parts), corrected


async def _run_plain_study_search(
    query: str,
    sort: str = "relevance",
    field_scope: str = "19",
    limit: int = 35,
    query_engine: QueryEngine | None = None,
) -> dict[str, Any]:
    """Execute a live study-mode literature search against OpenAlex (+ Crossref fallback)."""
    effective_query, was_corrected = normalize_study_query(query)
    if not effective_query:
        return {
            "query": query,
            "effective_query": "",
            "was_corrected": False,
            "items": [],
            "scholar_url": "https://scholar.google.com/",
        }

    sort_map = {
        "relevance": "relevance_score:desc",
        "newest": "publication_date:desc",
        "cited": "cited_by_count:desc",
    }
    oal_sort = sort_map.get(sort, "relevance_score:desc")

    field_filter = ""
    scope = str(field_scope or "").strip().lower()
    if scope and scope != "all" and scope.isdigit():
        field_filter = f"primary_topic.field.id:{scope},"

    # Handle domain-specific shorthand like standalone "LgQ" cleanly
    use_boolean_filter = effective_query.lower() in {"lgq", "lg q", "qlg"}
    if use_boolean_filter and query_engine is not None:
        compiled = query_engine.compile_plan(effective_query)
        q_bool = quote(sanitize_openalex_query(compiled.openalex_boolean), safe="")
        oal_url = (
            "https://api.openalex.org/works"
            f"?filter={field_filter}type:article|preprint,title_and_abstract.search:{q_bool}"
            f"&sort={oal_sort}&per-page={limit}"
        )
    else:
        oal_url = (
            "https://api.openalex.org/works"
            f"?search={quote(effective_query, safe='')}"
            f"&filter={field_filter}type:article|preprint"
            f"&sort={oal_sort}&per-page={limit}"
        )

    cr_sort = "published" if sort == "newest" else "relevance"
    cr_url = (
        "https://api.crossref.org/works"
        f"?query.bibliographic={quote(effective_query, safe='')}"
        f"&sort={cr_sort}&order=desc&rows=15"
    )

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    papers_by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=headers) as client:
        oal_resp, cr_resp = await asyncio.gather(
            client.get(with_key(oal_url)),
            client.get(cr_url),
            return_exceptions=True,
        )

        oal_results: list[dict[str, Any]] = []
        if not isinstance(oal_resp, Exception):
            note_response(oal_resp.status_code)
        if not isinstance(oal_resp, Exception) and oal_resp.status_code == 200:
            oal_results = (oal_resp.json().get("results") or [])

        # Retry OpenAlex across all fields if field-filtered search returned very few papers
        if len(oal_results) < 3 and field_filter and not use_boolean_filter:
            fallback_url = (
                "https://api.openalex.org/works"
                f"?search={quote(effective_query, safe='')}"
                f"&filter=type:article|preprint&sort={oal_sort}&per-page={limit}"
            )
            try:
                fb_resp = await client.get(with_key(fallback_url))
                if fb_resp.status_code == 200:
                    oal_results = fb_resp.json().get("results") or oal_results
            except Exception:
                pass

        for w in oal_results:
            p = parse_openalex_work(w)
            if p["title"]:
                cid = p["canonical_id"]
                if cid not in papers_by_id:
                    papers_by_id[cid] = p
                    ordered_ids.append(cid)

        # Merge Crossref hits when OpenAlex results are sparse
        if len(ordered_ids) < 12 and not isinstance(cr_resp, Exception) and cr_resp.status_code == 200:
            q_tokens = [
                t.lower() for t in TOKEN_WORD_RE.findall(effective_query) if len(t) >= 3
            ]
            for item in (cr_resp.json().get("message") or {}).get("items") or []:
                p = parse_crossref_work(item)
                if not p["title"]:
                    continue
                hay = f"{p['title']} {p['abstract']}".lower()
                if q_tokens and not any(t in hay for t in q_tokens):
                    continue
                cid = p["canonical_id"]
                if cid not in papers_by_id:
                    papers_by_id[cid] = p
                    ordered_ids.append(cid)

    terms = [t.lower() for t in TOKEN_WORD_RE.findall(effective_query) if len(t) >= 2]
    if query_engine is not None:
        compiled = query_engine.compile_plan(effective_query)
        terms = list(dict.fromkeys(terms + compiled.anchor_terms))

    items = [papers_by_id[cid] for cid in ordered_ids[:limit]]
    for idx, p in enumerate(items):
        p["matched_terms"] = terms
        p["score"] = max(50.0, 96.0 - idx * 1.1)

    return {
        "query": query,
        "effective_query": effective_query,
        "was_corrected": was_corrected,
        "error": BUDGET_MESSAGE if (not items and recently_rate_limited()) else "",
        "items": items,
        "scholar_url": f"https://scholar.google.com/scholar?q={quote_plus(effective_query)}",
    }


# ---------------------------------------------------------------------------
# Citation-style queries: "Zhao 2013 Tibet Lg Q", "Zhao EPSL Lg Q tibet"
# ---------------------------------------------------------------------------

JOURNAL_ALIASES: dict[str, tuple[str, str]] = {
    "epsl": ("0012-821X", "EPSL"),
    "jgr": ("2169-9356", "JGR Solid Earth"),
    "jgrb": ("2169-9356", "JGR Solid Earth"),
    "grl": ("1944-8007", "GRL"),
    "gji": ("0956-540X", "GJI"),
    "g3": ("1525-2027", "G3"),
    "tectonics": ("1944-9194", "Tectonics"),
    "tectonophysics": ("0040-1951", "Tectonophysics"),
    "pepi": ("0031-9201", "PEPI"),
    "geology": ("0091-7613", "Geology"),
    "bssa": ("0037-1106", "BSSA"),
    "srl": ("0895-0695", "SRL"),
    "ngeo": ("1752-0894", "Nature Geoscience"),
    "ncomms": ("2041-1723", "Nature Communications"),
    "commsenv": ("2662-4435", "Communications Earth & Environment"),
    "rog": ("1944-9208", "Reviews of Geophysics"),
    "esr": ("0012-8252", "Earth-Science Reviews"),
    "jaes": ("1367-9120", "J. Asian Earth Sciences"),
    "lithos": ("0024-4937", "Lithos"),
    "pnas": ("0027-8424", "PNAS"),
    "gondwana": ("1342-937X", "Gondwana Research"),
}
QUERY_FILLER = {"et", "al", "al.", "paper", "papers", "by", "the", "of", "in", "and", "for", "on"}
YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-3]\d)(?!\d)")


def parse_study_query(raw_query: str) -> dict[str, Any]:
    """Detect author / year / journal cues in a citation-style query.

    'Zhao 2013 Tibet Lg Q' -> author=['Zhao'], year=2013, keywords='Tibet Lg Q'
    'Zhao EPSL Lg Q tibet'  -> author=['Zhao'], journal=EPSL, keywords='Lg Q tibet'
    """
    text = re.sub(r"\s+", " ", (raw_query or "").strip())
    year_m = YEAR_RE.search(text)
    year = int(year_m.group(1)) if year_m else None
    if year_m:
        text = (text[: year_m.start()] + " " + text[year_m.end():]).strip()

    tokens = [t for t in re.split(r"[\s,;]+", text) if t]
    journal_issn, journal_label = "", ""
    remaining: list[str] = []
    for tok in tokens:
        key = re.sub(r"[^a-z0-9]", "", tok.lower())
        if key in JOURNAL_ALIASES and not journal_issn:
            journal_issn, journal_label = JOURNAL_ALIASES[key]
            continue
        if tok.lower().strip(".") in QUERY_FILLER:
            continue
        remaining.append(tok)

    authors: list[str] = []
    has_cue = bool(year or journal_issn)
    idx = 0
    while idx < len(remaining) and len(authors) < 2:
        tok = remaining[idx]
        core = re.sub(r"[^A-Za-z\-']", "", tok)
        is_name = (
            len(core) >= 3
            and core.lower() not in STUDY_VOCABULARY
            and core.lower() not in PROPER_NOUNS
            and (has_cue or core[0].isupper())
        )
        if not is_name:
            break
        authors.append(core.capitalize() if core.islower() else core)
        idx += 1
    # a lone capitalised word with no other cues is ambiguous -> only accept with extra keywords
    if authors and not has_cue and len(remaining) - len(authors) < 2:
        authors = []
        idx = 0

    keywords = " ".join(remaining[idx:])
    return {
        "authors": authors,
        "year": year,
        "journal_issn": journal_issn,
        "journal_label": journal_label,
        "keywords": keywords,
    }


def _first_author_matches(work: dict[str, Any], surname: str) -> bool:
    auths = work.get("authorships") or []
    if not auths:
        return False
    name = ((auths[0].get("author") or {}).get("display_name") or "").lower()
    return surname.lower() in re.findall(r"[a-z\-']+", name)


def _any_author_matches(work: dict[str, Any], surname: str) -> bool:
    for au in work.get("authorships") or []:
        name = ((au.get("author") or {}).get("display_name") or "").lower()
        if surname.lower() in re.findall(r"[a-z\-']+", name):
            return True
    return False


async def run_live_study_search(
    query: str,
    sort: str = "relevance",
    field_scope: str = "19",
    limit: int = 35,
    query_engine: QueryEngine | None = None,
) -> dict[str, Any]:
    """Study search with citation-style detection (author / year / journal / keywords)."""
    parsed = parse_study_query(query)
    if not (parsed["authors"] or parsed["year"] or parsed["journal_issn"]):
        return await _run_plain_study_search(query, sort, field_scope, limit, query_engine)

    kw_text, kw_corrected = normalize_study_query(parsed["keywords"])
    surname = parsed["authors"][0] if parsed["authors"] else ""
    year = parsed["year"]
    issn = parsed["journal_issn"]

    kw_filter = ""
    if kw_text.strip():
        qe = query_engine or QueryEngine()
        compiled = qe.compile_plan(kw_text)
        kw_filter = f"title_and_abstract.search:{quote(sanitize_openalex_query(compiled.openalex_boolean), safe='')}"

    base_filters = ["type:article|preprint"]
    scope = str(field_scope or "").strip().lower()
    if scope and scope != "all" and scope.isdigit():
        base_filters.insert(0, f"primary_topic.field.id:{scope}")
    if surname:
        base_filters.append(f"raw_author_name.search:{quote(surname, safe='')}")

    def build(year_filter: str, use_issn: bool, use_kw: bool) -> str:
        filters = list(base_filters)
        if year_filter:
            filters.append(year_filter)
        if use_issn and issn:
            filters.append(f"primary_location.source.issn:{issn}")
        if use_kw and kw_filter:
            filters.append(kw_filter)
        return (
            "https://api.openalex.org/works?filter=" + ",".join(filters)
            + "&sort=cited_by_count:desc&per-page=50"
        )

    attempts: list[tuple[int, str]] = []
    if year:
        attempts.append((0, build(f"publication_year:{year}", True, True)))
        attempts.append((1, build(f"publication_year:{year - 1}|{year}|{year + 1}", True, True)))
        attempts.append((2, build(f"publication_year:{year - 1}|{year}|{year + 1}", False, True)))
        attempts.append((3, build(f"publication_year:{year}", True, False)))
    else:
        attempts.append((0, build("", True, True)))
        attempts.append((2, build("", False, True)))
    attempts.append((4, build("", False, False)))

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    found: dict[str, tuple[int, dict[str, Any], dict[str, Any]]] = {}
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=headers) as client:
        for tier, url in attempts:
            if tier >= 3 and found:
                break
            try:
                resp = await client.get(with_key(url))
            except Exception:
                continue
            note_response(resp.status_code)
            if resp.status_code != 200:
                continue
            for w in resp.json().get("results") or []:
                p = parse_openalex_work(w)
                if p["title"] and p["canonical_id"] not in found:
                    found[p["canonical_id"]] = (tier, p, w)
            if len(found) >= 15:
                break

    def rank(entry: tuple[int, dict[str, Any], dict[str, Any]]) -> tuple[float, int]:
        tier, p, w = entry
        bonus = 0.0
        if surname:
            if _first_author_matches(w, surname):
                bonus += 40
            elif _any_author_matches(w, surname):
                bonus += 15
        if year and (p.get("pub_date") or "").startswith(str(year)):
            bonus += 20
        if issn and (p.get("issn") or "").lower() == issn.lower():
            bonus += 15
        return (bonus - tier * 12, int(p.get("cited_by_count") or 0))

    ordered = sorted(found.values(), key=rank, reverse=True)[:limit]
    terms = [t.lower() for t in TOKEN_WORD_RE.findall(kw_text) if len(t) >= 2]
    items: list[dict[str, Any]] = []
    for idx, (_tier, p, _w) in enumerate(ordered):
        p["matched_terms"] = terms
        p["score"] = max(50.0, 96.0 - idx * 1.1)
        items.append(p)

    parts: list[str] = []
    if surname:
        parts.append(f"author {' & '.join(parsed['authors'])}")
    if year:
        parts.append(str(year))
    if parsed["journal_label"]:
        parts.append(parsed["journal_label"])
    if kw_text.strip():
        parts.append(f'"{kw_text}"')
    interpretation = " · ".join(parts)
    scholar_q = " ".join(
        x for x in [("author:" + surname) if surname else "", kw_text, str(year or "")] if x
    )
    return {
        "query": query,
        "effective_query": interpretation,
        "was_corrected": kw_corrected,
        "interpretation": interpretation,
        "error": BUDGET_MESSAGE if (not items and recently_rate_limited()) else "",
        "items": items,
        "scholar_url": f"https://scholar.google.com/scholar?q={quote_plus(scholar_q)}",
    }

"""Dedicated live academic literature search with typo correction and cross-source fallback."""

from __future__ import annotations

import asyncio
import difflib
import re
from typing import Any
from urllib.parse import quote, quote_plus

import httpx

from .collectors import USER_AGENT, parse_crossref_work, parse_openalex_work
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


async def run_live_study_search(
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
            client.get(oal_url),
            client.get(cr_url),
            return_exceptions=True,
        )

        oal_results: list[dict[str, Any]] = []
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
                fb_resp = await client.get(fallback_url)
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
        "items": items,
        "scholar_url": f"https://scholar.google.com/scholar?q={quote_plus(effective_query)}",
    }

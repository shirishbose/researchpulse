"""Dedicated live academic literature search with typo correction and cross-source fallback."""

from __future__ import annotations

import asyncio
import difflib
import math
import re
from typing import Any
from urllib.parse import quote, quote_plus

import httpx

from .collectors import (
    ALLOWED_CROSSREF_TYPE_FILTERS,
    ALLOWED_OPENALEX_TYPES,
    USER_AGENT,
    deduplicate_papers,
    is_acceptable_manuscript,
    is_preprint_paper,
    parse_crossref_work,
    parse_openalex_work,
)
from .openalex import (
    BUDGET_MESSAGE,
    is_enabled as openalex_is_enabled,
    note_response,
    recently_rate_limited,
    with_key,
)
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
    # Thermochemical, geodynamics, mineral physics & computational geoscience
    "thermochemical", "thermo-chemical", "thermochemistry", "geochemical",
    "biogeochemical", "petrology", "petrological", "petrophysical", "mineralogy",
    "mineralogical", "hydrothermal", "magnetohydrodynamic", "convection",
    "convective", "buoyancy", "compositional", "heterogeneity", "heterogeneous",
    "llsvp", "llsvps", "ulvz", "ulvzs", "bridgmanite", "perovskite",
    "post-perovskite", "olivine", "peridotite", "eclogite", "basalt", "basaltic",
    "granite", "granitic", "gabbro", "pyrolite", "harzburgite", "craton",
    "cratonic", "keel", "rifting", "rift", "extension", "extensional",
    "compression", "compressional", "shortening", "convergence", "convergent",
    "divergence", "divergent", "backarc", "forearc", "foreland", "hinterland",
    "bayesian", "transdimensional", "adjoint", "interferometry", "eikonal",
    "helmholtz", "migration", "microseismic", "aftershock", "aftershocks",
    "foreshock", "rupture", "slip", "locking", "coupling", "geodesy", "geodetic",
    "insar", "gnss", "cryosphere", "hydrology", "hydrological", "paleoclimate",
    "palaeoclimate", "simulation", "simulations", "simulate", "simulated",
    "benchmark", "benchmarks", "finite", "element", "volume", "difference",
    "spectral", "coupled", "phase", "phases", "boundary", "layer", "core",
    "inner", "outer", "lower", "upper", "deep", "shallow", "regional", "global",
    "synthetic", "observation", "observations", "observational", "experimental",
    "analytical", "theoretical", "statistical", "probabilistic", "deterministic",
    "computational", "numerical", "geophysical", "geological", "tectonic",
    "tectonics", "plumes", "slabs", "piles", "pile", "density", "temperature",
    "pressure", "entropy", "enthalpy", "melting", "crystallization", "diffusion",
    "advection", "conduction", "radiogenic", "cooling", "heating", "hydration",
    "dehydration", "serpentinization", "metasomatism", "differentiation",
    "segregation", "entrainment", "mixing", "stirring", "recycling", "subduct",
    # Multi-field scientific terms
    "climate", "monsoon", "glacier", "glacial", "permafrost", "carbon", "ocean",
    "oceanic", "continental", "atmosphere", "atmospheric", "aerosol", "precipitation",
    "flooding", "hazard", "hazards", "landslide", "tsunami", "machine", "learning",
    "neural", "network", "networks", "quantum", "genome", "protein", "catalyst",
    "battery", "material", "materials", "synthesis", "spectroscopy", "microscopy",
    "dynamics", "transport", "energy", "radiation", "sensor", "satellite", "radar",
    "algorithm", "algorithms", "optimization", "transformer", "classification",
    "regression", "clustering", "prediction", "forecasting", "analysis",
}

SCIENTIFIC_SUFFIXES: tuple[str, ...] = (
    "ical", "chemical", "thermal", "mechanical", "dynamic", "dynamics",
    "tectonic", "seismic", "magnetic", "metric", "graphic", "graphy",
    "logy", "logical", "physics", "physical", "metry", "scopy", "tomy",
    "tion", "sion", "ment", "ness", "ity", "ism", "ist", "ous", "ive",
    "ing", "ised", "ized", "ising", "izing", "atory", "ology", "sphere",
)


def _looks_like_scientific_word(word: str) -> bool:
    """Return True if a token looks like a scientific/technical noun or adjective rather than a surname."""
    w = re.sub(r"[^a-z]", "", (word or "").lower())
    if len(w) >= 12:
        return True
    if len(w) >= 6 and w.endswith(SCIENTIFIC_SUFFIXES):
        return True
    return False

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


def normalize_study_query(
    raw_query: str,
    extra_vocab: set[str] | None = None,
) -> tuple[str, bool]:
    """Correct common typos against scientific/geographic terms while keeping valid text."""
    text = re.sub(r"\s+", " ", (raw_query or "").strip())
    if not text:
        return "", False

    vocab = STUDY_VOCABULARY | extra_vocab if extra_vocab else STUDY_VOCABULARY
    corrected = False
    out_parts: list[str] = []
    for tok in text.split(" "):
        m = re.match(r"^([^A-Za-z0-9]*)([A-Za-z0-9\-]+)([^A-Za-z0-9]*)$", tok)
        if not m:
            out_parts.append(tok)
            continue
        prefix, core, suffix = m.groups()
        core_l = core.lower()
        if core.isalpha() and len(core) >= 5 and core_l not in vocab:
            cutoff = 0.78 if len(core) >= 6 else 0.83
            matches = difflib.get_close_matches(core_l, vocab, n=1, cutoff=cutoff)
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
    limit: int = 24,
    query_engine: QueryEngine | None = None,
    page: int = 1,
    extra_vocab: set[str] | None = None,
) -> dict[str, Any]:
    """Execute a live paginated study-mode literature search against OpenAlex (+ Crossref fallback)."""
    page = max(1, int(page or 1))
    page_size = max(6, min(50, int(limit or 24)))
    effective_query, was_corrected = normalize_study_query(query, extra_vocab=extra_vocab)
    if not effective_query:
        return {
            "query": query,
            "effective_query": "",
            "was_corrected": False,
            "items": [],
            "page": page,
            "page_size": page_size,
            "total_count": 0,
            "has_next": False,
            "scholar_url": "https://scholar.google.com/",
        }

    sort_map = {
        "relevance": "relevance_score:desc",
        "newest": "publication_date:desc",
        "oldest": "publication_date:asc",
        "cited": "cited_by_count:desc",
    }
    oal_sort = sort_map.get(sort, "relevance_score:desc")

    field_filter = ""
    scope = str(field_scope or "").strip().lower()
    if scope and scope != "all" and scope.isdigit():
        field_filter = f"primary_topic.field.id:{scope},"

    # Expand domain shorthand like "LgQ" / "Lg Q" / "Qlg" even inside multi-word queries (e.g. "LgQ tomography")
    has_lgq = bool(re.search(r"\b(?:lgq|qlg|lg[\s\-]+q)\b", effective_query, flags=re.IGNORECASE))
    use_boolean_filter = has_lgq and query_engine is not None
    fetch_n = min(50, page_size + 12)  # Over-fetch slightly so filtering/dedup still fills a full page
    if use_boolean_filter and query_engine is not None:
        compiled = query_engine.compile_plan(effective_query)
        q_bool = quote(sanitize_openalex_query(compiled.openalex_boolean), safe="")
        oal_url = (
            "https://api.openalex.org/works"
            f"?filter={field_filter}type:{ALLOWED_OPENALEX_TYPES},title_and_abstract.search:{q_bool}"
            f"&sort={oal_sort}&per-page={fetch_n}&page={page}"
        )
    else:
        oal_url = (
            "https://api.openalex.org/works"
            f"?search={quote(effective_query, safe='')}"
            f"&filter={field_filter}type:{ALLOWED_OPENALEX_TYPES}"
            f"&sort={oal_sort}&per-page={fetch_n}&page={page}"
        )

    cr_query_text = (
        re.sub(r"\b(?:lgq|qlg)\b", "Lg Q attenuation", effective_query, flags=re.IGNORECASE)
        if has_lgq
        else effective_query
    )
    # Crossref's server-side sort=published returns off-topic loose-OR hits from 2027/1833;
    # fetch a relevant pool and sort locally by Year desc/asc or citations instead.
    cr_local_sort = sort in ("newest", "oldest", "cited")
    cr_rows = 100 if cr_local_sort else fetch_n
    cr_offset = 0 if cr_local_sort else (page - 1) * page_size
    cr_type_filter = ",".join(ALLOWED_CROSSREF_TYPE_FILTERS)
    cr_url = (
        "https://api.crossref.org/works"
        f"?query.bibliographic={quote(cr_query_text, safe='')}"
        f"&filter={cr_type_filter}"
        f"&sort=relevance&order=desc&rows={cr_rows}&offset={cr_offset}"
    )

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    collected: list[dict[str, Any]] = []
    oal_total = 0
    cr_total = 0

    use_oal = openalex_is_enabled() and not recently_rate_limited(window=45.0)
    async with httpx.AsyncClient(timeout=7.5, follow_redirects=True, headers=headers) as client:
        if use_oal:
            oal_resp, cr_resp = await asyncio.gather(
                client.get(with_key(oal_url)),
                client.get(cr_url),
                return_exceptions=True,
            )
        else:
            oal_resp = None
            try:
                cr_resp = await client.get(cr_url)
            except Exception as exc:
                cr_resp = exc

        oal_results: list[dict[str, Any]] = []
        if oal_resp is not None and not isinstance(oal_resp, Exception):
            note_response(oal_resp.status_code)
        if oal_resp is not None and not isinstance(oal_resp, Exception) and oal_resp.status_code == 200:
            oal_json = oal_resp.json()
            oal_results = oal_json.get("results") or []
            oal_total = int((oal_json.get("meta") or {}).get("count") or 0)

        # Retry OpenAlex across all fields if field-filtered search returned very few papers
        if use_oal and len(oal_results) < 3 and field_filter and not use_boolean_filter:
            fallback_url = (
                "https://api.openalex.org/works"
                f"?search={quote(effective_query, safe='')}"
                f"&filter=type:{ALLOWED_OPENALEX_TYPES}&sort={oal_sort}&per-page={fetch_n}&page={page}"
            )
            try:
                fb_resp = await client.get(with_key(fallback_url))
                if fb_resp.status_code == 200:
                    fb_json = fb_resp.json()
                    oal_results = fb_json.get("results") or oal_results
                    oal_total = max(oal_total, int((fb_json.get("meta") or {}).get("count") or 0))
            except Exception:
                pass

        for w in oal_results:
            p = parse_openalex_work(w)
            if is_acceptable_manuscript(p):
                collected.append(p)

        # Merge Crossref hits when OpenAlex results are sparse or disabled/rate-limited
        raw_cr_count = 0
        if len(collected) < page_size and not isinstance(cr_resp, Exception) and cr_resp.status_code == 200:
            cr_msg = cr_resp.json().get("message") or {}
            cr_items = cr_msg.get("items") or []
            raw_cr_count = len(cr_items)
            q_tokens = [
                t.lower() for t in TOKEN_WORD_RE.findall(cr_query_text) if len(t) >= 3
            ]
            if has_lgq and "lg" not in q_tokens:
                q_tokens.append("lg")
            for item in cr_items:
                p = parse_crossref_work(item)
                if not is_acceptable_manuscript(p):
                    continue
                hay = f"{p['title']} {p['abstract']} {p.get('journal', '')}".lower()
                if has_lgq and not re.search(r"\b(?:lg|lgq|qlg)\b", hay):
                    continue
                if q_tokens:
                    matched_n = sum(1 for t in q_tokens if t in hay)
                    min_req = 2 if (len(q_tokens) >= 2 and sort in ("newest", "oldest")) else 1
                    if matched_n < min_req:
                        continue
                collected.append(p)

    # Strict title + DOI deduplication (prefers published manuscripts over preprints)
    deduped = deduplicate_papers(collected)
    if sort == "relevance":
        # Lightly prioritize published manuscripts/reviews/chapters over preprints while preserving rank order
        deduped = sorted(
            enumerate(deduped),
            key=lambda pair: (1 if is_preprint_paper(pair[1]) else 0, pair[0]),
        )
        deduped = [p for _i, p in deduped]
    elif sort == "newest" and oal_total == 0:
        deduped.sort(key=lambda p: (str(p.get("pub_date") or ""), int(p.get("cited_by_count") or 0)), reverse=True)
    elif sort == "oldest" and oal_total == 0:
        deduped.sort(key=lambda p: (str(p.get("pub_date") or "9999"), -int(p.get("cited_by_count") or 0)))
    elif sort == "cited" and oal_total == 0:
        deduped.sort(key=lambda p: (int(p.get("cited_by_count") or 0), str(p.get("pub_date") or "")), reverse=True)

    terms = [t.lower() for t in TOKEN_WORD_RE.findall(effective_query) if len(t) >= 2]
    if query_engine is not None:
        compiled = query_engine.compile_plan(effective_query)
        terms = list(dict.fromkeys(terms + compiled.anchor_terms))

    if cr_local_sort and oal_total == 0:
        start_i = (page - 1) * page_size
        items = deduped[start_i : start_i + page_size]
        total_est = len(deduped)
        has_next = (start_i + page_size) < len(deduped)
    else:
        items = deduped[:page_size]
        # Only report OpenAlex's scoped total_count (Crossref's total-results is an inflated single-word OR count)
        total_est = oal_total if oal_total > 0 else 0
        has_more_source = (
            len(oal_results) >= page_size
            or raw_cr_count >= page_size
            or len(deduped) > page_size
        )
        has_next = bool(items) and has_more_source and page < 25 and (total_est == 0 or (page * page_size) < total_est)

    for idx, p in enumerate(items):
        p["matched_terms"] = terms
        p["score"] = max(50.0, 96.0 - idx * 1.1)

    return {
        "query": query,
        "effective_query": effective_query,
        "was_corrected": was_corrected,
        "error": BUDGET_MESSAGE if (not items and recently_rate_limited()) else "",
        "items": items,
        "page": page,
        "page_size": page_size,
        "total_count": total_est,
        "has_next": has_next,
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


INITIAL_RE = re.compile(r"^[A-Za-z](?:\.|-?[A-Za-z]\.?)?$")
PHASE_TERMS: set[str] = {
    "lg", "lgq", "qlg", "sn", "pn", "pg", "rg", "vs", "vp", "qc", "q0", "sks", "ps", "sp",
}
DOUBLEABLE_CONSONANTS = set("bdfgklmnprstz")


def _surname_spelling_variants(surname: str) -> list[str]:
    """Generate common spelling typo variants (e.g. 'Kennet' -> ['Kennett'], 'Mitchel' -> ['Mitchell'])."""
    s = re.sub(r"[^A-Za-z\-']", "", surname or "")
    if len(s) < 4:
        return []
    variants: list[str] = []
    # 1. Missing double final consonant (Kennet -> Kennett, Mitchel -> Mitchell, Herman -> Hermann)
    if s[-1].lower() in DOUBLEABLE_CONSONANTS and s[-1].lower() != s[-2].lower():
        variants.append(s + s[-1].lower())
    # 2. Deduplicated double consonant (Kennett -> Kennet, Tapponnier -> Tapponier)
    dedup = re.sub(r"([A-Za-z])\1+", r"\1", s)
    if dedup.lower() != s.lower() and len(dedup) >= 3:
        variants.append(dedup)
    # 3. Missing double internal consonant right before trailing -er / -or / -el / -on / -en
    for suf in ("er", "or", "el", "on", "en", "ar", "ier"):
        if s.lower().endswith(suf) and len(s) > len(suf) + 2:
            stem = s[: -len(suf)]
            if stem[-1].lower() in DOUBLEABLE_CONSONANTS and stem[-1].lower() != stem[-2].lower():
                variants.append(stem + stem[-1].lower() + s[-len(suf):])
    # Deduplicate preserving order
    out: list[str] = []
    seen = {s.lower()}
    for v in variants:
        if v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out[:2]


def _author_swap_variants(initial: str, surname: str) -> list[tuple[str, str]]:
    """Generate spoonerism swaps such as ('T', 'Pan') -> [('P', 'Tan')]."""
    init_c = re.sub(r"[^A-Za-z]", "", initial or "")[:1]
    sur_c = re.sub(r"[^A-Za-z\-']", "", surname or "")
    if not init_c or len(sur_c) < 2 or init_c.lower() == sur_c[0].lower():
        return []
    swapped_init = sur_c[0].upper()
    swapped_sur = init_c.upper() + sur_c[1:].lower()
    return [(swapped_init, swapped_sur)]


def parse_study_query(raw_query: str) -> dict[str, Any]:
    """Detect author (with optional initial), year, journal, and keywords in citation queries.

    Examples:
      'Zhao 2013 Tibet EPSL'      -> author=['Zhao'], year=2013, journal=EPSL, keywords='Tibet'
      'P Tan 2023 gondwana S wave'-> initial='P', author=['Tan'], year=2023, journal=Gondwana, keywords='S wave'
      'T Pan 2023'                -> initial='T', author=['Pan'], swap_candidates=[('P', 'Tan')], year=2023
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

    author_initial = ""
    authors: list[str] = []
    has_cue = bool(year or journal_issn)
    idx = 0

    # Handle leading initial(s) like "P Tan", "P. Tan", "L.-F. Zhao", "T Pan"
    if len(remaining) >= 2 and INITIAL_RE.match(remaining[0]):
        next_core = re.sub(r"[^A-Za-z\-']", "", remaining[1])
        if (
            len(next_core) >= 2
            and next_core.lower() not in STUDY_VOCABULARY
            and next_core.lower() not in PROPER_NOUNS
            and (has_cue or next_core[0].isupper())
        ):
            author_initial = re.sub(r"[^A-Za-z]", "", remaining[0])[0].upper()
            authors.append(next_core.capitalize() if next_core.islower() else next_core)
            idx = 2

    if not authors:
        if idx < len(remaining):
            tok = remaining[idx]
            core = re.sub(r"[^A-Za-z\-']", "", tok)
            min_len = 2 if has_cue else 3
            is_name = (
                len(core) >= min_len
                and core.lower() not in STUDY_VOCABULARY
                and core.lower() not in PROPER_NOUNS
                and core.lower() not in PHASE_TERMS
                and (has_cue or (core[0].isupper() and not _looks_like_scientific_word(core)))
            )
            if is_name:
                authors.append(core.capitalize() if core.islower() else core)
                idx += 1

    # A lone capitalised word with no other cues is ambiguous -> require extra keywords
    if authors and not author_initial and not has_cue and len(remaining) - len(authors) < 2:
        authors = []
        idx = 0

    kw_tokens = list(remaining[idx:])

    # Detect an unrecognized trailing/embedded surname when all other tokens are known domain/phase terms
    # e.g. "crustal Lg kennet" -> author=['Kennet'], keywords='crustal Lg'
    if not authors and len(kw_tokens) >= 2:
        known_mask: list[bool] = []
        unknown_indices: list[int] = []
        for i, tok in enumerate(kw_tokens):
            core = re.sub(r"[^A-Za-z\-']", "", tok)
            core_l = core.lower()
            is_known = (
                core_l in STUDY_VOCABULARY
                or core_l in PROPER_NOUNS
                or core_l in PHASE_TERMS
                or len(core) <= 2
            )
            known_mask.append(is_known)
            if not is_known and core.isalpha() and len(core) >= 4 and not _looks_like_scientific_word(core):
                # Only treat as author if it is NOT a close typo of a domain/region term
                if not difflib.get_close_matches(core_l, STUDY_VOCABULARY, n=1, cutoff=0.78):
                    unknown_indices.append(i)
        if len(unknown_indices) == 1 and sum(known_mask) >= 1:
            u_idx = unknown_indices[0]
            if u_idx in (0, len(kw_tokens) - 1):
                core = re.sub(r"[^A-Za-z\-']", "", kw_tokens[u_idx])
                authors.append(core.capitalize() if core.islower() else core)
                kw_tokens.pop(u_idx)

    swap_candidates = (
        _author_swap_variants(author_initial, authors[0])
        if author_initial and authors
        else []
    )
    spelling_variants = _surname_spelling_variants(authors[0]) if authors else []
    keywords = " ".join(kw_tokens)
    return {
        "author_initial": author_initial,
        "authors": authors,
        "swap_candidates": swap_candidates,
        "spelling_variants": spelling_variants,
        "year": year,
        "journal_issn": journal_issn,
        "journal_label": journal_label,
        "keywords": keywords,
    }


def _name_matches(display_name: str, surname: str, initial: str = "") -> bool:
    tokens = re.findall(r"[a-z\-']+", (display_name or "").lower())
    if not tokens or surname.lower() not in tokens:
        return False
    if not initial:
        return True
    init_l = initial.lower()
    # Given name (first token or any non-surname token) starts with the initial
    other_tokens = [t for t in tokens if t != surname.lower()]
    return any(t.startswith(init_l) for t in other_tokens) or tokens[0].startswith(init_l)


def _author_match_score(
    authors_list: list[str],
    surname: str,
    initial: str,
    swap_candidates: list[tuple[str, str]],
) -> tuple[float, bool]:
    """Score author match against exact (initial, surname) and spoonerism swaps.

    Returns (bonus_score, matched_via_swap).
    """
    if not surname or not authors_list:
        return 0.0, False

    first = authors_list[0]
    if _name_matches(first, surname, initial):
        return 60.0 if initial else 48.0, False
    if initial and _name_matches(first, surname, ""):
        return 36.0, False

    for sw_init, sw_sur in swap_candidates:
        if _name_matches(first, sw_sur, sw_init):
            return 54.0, True
        if _name_matches(first, sw_sur, ""):
            return 34.0, True

    for au in authors_list[1:]:
        if _name_matches(au, surname, initial):
            return 24.0, False
        if _name_matches(au, surname, ""):
            return 16.0, False
        for sw_init, sw_sur in swap_candidates:
            if _name_matches(au, sw_sur, sw_init):
                return 22.0, True

    # Fuzzy surname similarity on first author as last resort
    first_tokens = re.findall(r"[a-z\-']+", first.lower())
    if first_tokens:
        best_ratio = max(difflib.SequenceMatcher(None, surname.lower(), t).ratio() for t in first_tokens)
        if best_ratio >= 0.78:
            return 14.0, True

    return 0.0, False


async def run_live_study_search(
    query: str,
    sort: str = "relevance",
    field_scope: str = "19",
    limit: int = 24,
    query_engine: QueryEngine | None = None,
    page: int = 1,
    extra_vocab: set[str] | None = None,
) -> dict[str, Any]:
    """Study search with citation-style detection, initial/surname swap tolerance, pagination, and Crossref fallback."""
    page = max(1, int(page or 1))
    page_size = max(6, min(50, int(limit or 24)))
    parsed = parse_study_query(query)
    if not (parsed["authors"] or parsed["year"] or parsed["journal_issn"]):
        return await _run_plain_study_search(
            query, sort, field_scope, page_size, query_engine, page=page, extra_vocab=extra_vocab
        )

    kw_text, kw_corrected = normalize_study_query(parsed["keywords"], extra_vocab=extra_vocab)
    surname = parsed["authors"][0] if parsed["authors"] else ""
    initial = parsed["author_initial"]
    swap_candidates: list[tuple[str, str]] = list(parsed["swap_candidates"])
    for sp_var in parsed.get("spelling_variants") or []:
        swap_candidates.append((initial, sp_var))
    year = parsed["year"]
    issn = parsed["journal_issn"]

    qe = query_engine or QueryEngine()
    kw_filter = ""
    kw_terms: list[str] = []
    cr_kw_expanded = kw_text.strip()
    if kw_text.strip():
        compiled = qe.compile_plan(kw_text)
        kw_filter = f"title_and_abstract.search:{quote(sanitize_openalex_query(compiled.openalex_boolean), safe='')}"
        kw_terms = list(
            dict.fromkeys(
                [t.lower() for t in TOKEN_WORD_RE.findall(kw_text) if len(t) >= 2]
                + compiled.anchor_terms
            )
        )
        # Include helpful domain expansion words (e.g. "guided wave" for "Lg") in Crossref query
        extra_cr = [t for t in ("guided wave",) if t in compiled.anchor_terms and t not in cr_kw_expanded.lower()]
        if extra_cr:
            cr_kw_expanded = f"{cr_kw_expanded} {' '.join(extra_cr)}".strip()

    scope = str(field_scope or "").strip().lower()
    field_f = f"primary_topic.field.id:{scope}" if (scope and scope != "all" and scope.isdigit()) else ""

    def build_oal(author_q: str, year_f: str, use_issn: bool, use_kw: bool) -> str:
        filters = [f"type:{ALLOWED_OPENALEX_TYPES}"]
        if field_f and not use_issn:
            filters.insert(0, field_f)
        if author_q:
            filters.append(f"raw_author_name.search:{quote(author_q, safe='')}")
        if year_f:
            filters.append(year_f)
        if use_issn and issn:
            filters.append(f"primary_location.source.issn:{issn}")
        if use_kw and kw_filter:
            filters.append(kw_filter)
        return (
            "https://api.openalex.org/works?filter=" + ",".join(filters)
            + "&sort=cited_by_count:desc&per-page=35"
        )

    def build_cr(author_q: str, use_kw: bool, use_issn: bool, year_val: int | None, cr_kw: str = "") -> str:
        params: list[str] = []
        kw_val = (cr_kw or kw_text).strip()
        if author_q and not use_kw:
            params.append(f"query.author={quote(author_q, safe='')}")
        elif author_q and use_kw and kw_val:
            params.append(f"query.author={quote(author_q, safe='')}")
            params.append(f"query={quote(kw_val, safe='')}")
        else:
            q_bits = [b for b in (author_q, kw_val if use_kw else "") if b]
            if q_bits:
                params.append(f"query={quote(' '.join(q_bits), safe='')}")
        c_filters: list[str] = list(ALLOWED_CROSSREF_TYPE_FILTERS)
        if use_issn and issn:
            c_filters.append(f"issn:{issn}")
        if year_val:
            c_filters.append(f"from-pub-date:{year_val}-01-01")
            c_filters.append(f"until-pub-date:{year_val}-12-31")
        if c_filters:
            params.append("filter=" + ",".join(c_filters))
        params.append("rows=30")
        return "https://api.crossref.org/works?" + "&".join(params)

    author_variants: list[tuple[str, str]] = []
    if surname:
        author_variants.append((initial, surname))
    for sw_init, sw_sur in swap_candidates:
        if (sw_init, sw_sur) not in author_variants:
            author_variants.append((sw_init, sw_sur))

    oal_urls: list[tuple[int, str]] = []
    cr_urls: list[tuple[int, str]] = []

    for v_idx, (_vi, v_sur) in enumerate(author_variants or [("", "")]):
        base_tier = v_idx * 2
        if year:
            oal_urls.append((base_tier, build_oal(v_sur, f"publication_year:{year}", True, True)))
            oal_urls.append((base_tier + 1, build_oal(v_sur, f"publication_year:{year}", True, False)))
            cr_urls.append((base_tier, build_cr(v_sur, False, True, year)))
            if kw_text.strip():
                cr_urls.append((base_tier + 1, build_cr(v_sur, True, True, year, cr_kw=cr_kw_expanded)))
        else:
            oal_urls.append((base_tier, build_oal(v_sur, "", True, True)))
            cr_urls.append((base_tier, build_cr(v_sur, True, True, None, cr_kw=cr_kw_expanded)))
            if cr_kw_expanded != kw_text.strip():
                cr_urls.append((base_tier + 1, build_cr(v_sur, True, True, None, cr_kw=kw_text)))

    # If still sparse and year+issn exist, allow relaxing author completely
    if year and issn:
        cr_urls.append((6, build_cr("", True, True, year)))

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    found: dict[str, tuple[int, dict[str, Any]]] = {}

    async with httpx.AsyncClient(timeout=7.5, follow_redirects=True, headers=headers) as client:
        # Run OpenAlex (when enabled & not rate-limited) and Crossref IN PARALLEL for fast loading
        oal_slice = oal_urls[:3] if (openalex_is_enabled() and not recently_rate_limited(window=45.0)) else []
        cr_slice = cr_urls[:4]
        tasks = [client.get(with_key(url)) for _t, url in oal_slice] + [client.get(url) for _t, url in cr_slice]
        resps = await asyncio.gather(*tasks, return_exceptions=True)

        for (tier, _url), resp in zip(oal_slice, resps[: len(oal_slice)]):
            if isinstance(resp, Exception):
                continue
            note_response(resp.status_code)
            if resp.status_code != 200:
                continue
            for w in resp.json().get("results") or []:
                p = parse_openalex_work(w)
                if not is_acceptable_manuscript(p):
                    continue
                if p["canonical_id"] not in found:
                    found[p["canonical_id"]] = (tier, p)

        for (tier, _url), resp in zip(cr_slice, resps[len(oal_slice) :]):
            if isinstance(resp, Exception) or resp.status_code != 200:
                continue
            for item in (resp.json().get("message") or {}).get("items") or []:
                p = parse_crossref_work(item)
                if not is_acceptable_manuscript(p):
                    continue
                cid = p["canonical_id"]
                if cid not in found:
                    found[cid] = (tier, p)
                else:
                    prev_tier, prev_p = found[cid]
                    if p["cited_by_count"] > prev_p.get("cited_by_count", 0):
                        prev_p["cited_by_count"] = p["cited_by_count"]
                    if len(p["authors"]) > len(prev_p.get("authors") or []):
                        prev_p["authors"] = p["authors"]
                    found[cid] = (min(prev_tier, tier), prev_p)

    # Deduplicate by normalized title + DOI so preprint + published duplicates never repeat
    deduped_candidates = deduplicate_papers([p for _tier, p in found.values()])
    tier_by_cid = {p["canonical_id"]: t for t, p in found.values()}

    # Filter & rank all collected candidates accurately
    scored_entries: list[tuple[float, int, bool, dict[str, Any]]] = []
    for p in deduped_candidates:
        tier = tier_by_cid.get(p["canonical_id"], 1)
        au_bonus, via_swap = _author_match_score(p.get("authors") or [], surname, initial, swap_candidates)
        # Skip unrelated authors when user explicitly named an author
        if surname and au_bonus == 0.0:
            continue

        year_bonus = 0.0
        pub_year = (p.get("pub_date") or "")[:4]
        if year and pub_year.isdigit():
            diff = abs(int(pub_year) - year)
            if diff == 0:
                year_bonus = 25.0
            elif diff == 1:
                year_bonus = 8.0
            else:
                continue  # Wrong year for an explicit year citation query

        issn_bonus = 20.0 if (issn and (p.get("issn") or "").lower() == issn.lower()) else 0.0

        kw_bonus = 0.0
        if kw_terms:
            hay = f"{p.get('title', '')} {p.get('abstract', '')}".lower()
            hay_norm = re.sub(r"[-/]+", " ", hay)
            hits = 0
            for t in kw_terms:
                if len(t) <= 3:
                    if re.search(rf"\b{re.escape(t)}\b", hay_norm):
                        hits += 1
                elif t in hay_norm:
                    hits += 1
            anchor_hits = 0
            if compiled and compiled.anchor_terms:
                for a in compiled.anchor_terms:
                    a_norm = re.sub(r"[-/]+", " ", a.lower()).strip()
                    if len(a_norm) >= 4 and a_norm not in kw_terms and a_norm in hay_norm:
                        anchor_hits += 1
            kw_bonus = min(36.0, hits * 14.0 + anchor_hits * 10.0)

        cites = int(p.get("cited_by_count") or 0)
        cite_bonus = min(30.0, math.log1p(max(0, cites)) * 6.5)
        pub_bonus = 0.0 if is_preprint_paper(p) else 6.0
        total_score = au_bonus + year_bonus + issn_bonus + kw_bonus + cite_bonus + pub_bonus - tier * 1.5
        scored_entries.append((total_score, cites, via_swap, p))

    if sort == "newest":
        scored_entries.sort(key=lambda e: (str(e[3].get("pub_date") or ""), e[0]), reverse=True)
    elif sort == "oldest":
        scored_entries.sort(key=lambda e: (str(e[3].get("pub_date") or "9999"), -e[0]))
    elif sort == "cited":
        scored_entries.sort(key=lambda e: (e[1], e[0]), reverse=True)
    else:
        scored_entries.sort(key=lambda e: (e[0], e[1]), reverse=True)

    # Safety fallback: if an inferred author (without explicit year/journal cue) found 0 papers,
    # treat the entire query as a normal topic search so scientific terms never return empty.
    if not scored_entries and surname and not year and not issn:
        return await _run_plain_study_search(
            query, sort, field_scope, page_size, query_engine, page=page, extra_vocab=extra_vocab
        )

    total_count = len(scored_entries)
    start_idx = (page - 1) * page_size
    ordered = scored_entries[start_idx : start_idx + page_size]

    items: list[dict[str, Any]] = []
    matched_swap_label = ""
    for idx, (_sc, _cites, via_swap, p) in enumerate(ordered):
        if idx == 0 and via_swap and p.get("authors"):
            matched_swap_label = p["authors"][0]
        p["matched_terms"] = kw_terms
        p["score"] = max(50.0, 96.0 - (start_idx + idx) * 1.1)
        items.append(p)

    parts: list[str] = []
    if surname:
        au_disp = f"{initial}. {surname}" if initial else surname
        if matched_swap_label:
            parts.append(f"author {matched_swap_label} (from {au_disp})")
        else:
            parts.append(f"author {au_disp}")
    if year:
        parts.append(str(year))
    if parsed["journal_label"]:
        parts.append(parsed["journal_label"])
    if kw_text.strip():
        parts.append(f'"{kw_text}"')
    interpretation = " · ".join(parts)

    scholar_q = " ".join(
        x for x in [f"{initial} {surname}".strip() if surname else "", parsed["journal_label"], kw_text, str(year or "")] if x
    )
    return {
        "query": query,
        "effective_query": interpretation,
        "was_corrected": kw_corrected or bool(matched_swap_label),
        "interpretation": interpretation,
        "error": BUDGET_MESSAGE if (not items and recently_rate_limited()) else "",
        "items": items,
        "page": page,
        "page_size": page_size,
        "total_count": total_count,
        "has_next": (start_idx + page_size) < total_count,
        "scholar_url": f"https://scholar.google.com/scholar?q={quote_plus(scholar_q)}",
    }

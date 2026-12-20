"""Smart geophysics query compilation and paper relevance scoring."""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import quote_plus

from .config_manager import ConfigManager

OPENALEX_FORBIDDEN_RE = re.compile(r"[,:]+")
TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NOISY_SOURCE_TOKENS = (
    "figshare",
    "zenodo",
    "egu general assembly",
    "conference abstracts",
)


def sanitize_openalex_query(query: str) -> str:
    """Strip commas and colons reserved by OpenAlex filter syntax."""
    cleaned = OPENALEX_FORBIDDEN_RE.sub(" ", query or "")
    return re.sub(r"\s+", " ", cleaned).strip()


@functools.lru_cache(maxsize=2048)
def _phrase_pattern(term: str) -> re.Pattern[str]:
    """Build and cache a boundary-aware regex for an academic phrase or symbol."""
    escaped = re.escape(term.strip().lower())
    # Allow flexible whitespace or hyphen inside multi-word phrases
    escaped = escaped.replace(r"\ ", r"[\s\-]+").replace(r"\-", r"[\s\-]*")
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", re.IGNORECASE)


@dataclass
class CompiledPlan:
    """Compiled multi-source search specification for a Research Plan."""

    plan_id: str
    title: str
    openalex_boolean: str
    crossref_query: str
    scholar_query: str
    google_scholar_url: str
    google_web_url: str
    concept_groups: list[list[str]] = field(default_factory=list)
    anchor_terms: list[str] = field(default_factory=list)
    soft_terms: list[str] = field(default_factory=list)


class QueryEngine:
    """Compiles plain-English research plans into academic boolean queries and scores papers."""

    def __init__(self, config_manager: ConfigManager | None = None) -> None:
        self.config_manager = config_manager or ConfigManager()
        self._synonyms_cache: dict[str, Any] | None = None
        self._compiled_cache: dict[tuple[str, str, str], CompiledPlan] = {}

    def reload_synonyms(self) -> dict[str, Any]:
        """Reload domain synonym lexicon from YAML."""
        self._synonyms_cache = self.config_manager.load_synonyms()
        self._compiled_cache.clear()
        return self._synonyms_cache

    @property
    def synonyms(self) -> dict[str, Any]:
        if self._synonyms_cache is None:
            self._synonyms_cache = self.config_manager.load_synonyms()
        return self._synonyms_cache

    def compile_plan(
        self,
        plan_title: str,
        custom_query: str = "",
        plan_id: str = "",
    ) -> CompiledPlan:
        """Compile a plain-English research plan into OpenAlex, Crossref, and Scholar queries."""
        cache_key = (plan_id, plan_title, custom_query)
        if cache_key in self._compiled_cache:
            return self._compiled_cache[cache_key]

        syn = self.synonyms
        concepts: dict[str, Any] = syn.get("concepts") or {}
        stopwords = {w.lower() for w in (syn.get("conversational_stopwords") or [])}
        soft_modifiers = {w.lower() for w in (syn.get("soft_modifiers") or [])}

        if custom_query and custom_query.strip():
            cleaned_custom = sanitize_openalex_query(custom_query)
            raw_tokens = [
                t for t in TOKEN_RE.findall(cleaned_custom.lower())
                if t not in stopwords and t not in {"and", "or", "not"}
            ]
            anchor_terms = list(dict.fromkeys(raw_tokens))
            concept_groups = [[t] for t in anchor_terms[:4]] if anchor_terms else []
            crossref_q = " ".join(anchor_terms[:6]) or cleaned_custom
            scholar_q = cleaned_custom
            result = self._finalize_compiled(
                plan_id=plan_id,
                title=plan_title,
                openalex_boolean=cleaned_custom,
                crossref_query=crossref_q,
                scholar_query=scholar_q,
                concept_groups=concept_groups,
                anchor_terms=anchor_terms,
                soft_terms=[],
            )
            self._compiled_cache[cache_key] = result
            return result

        norm_title = re.sub(r"\s+", " ", plan_title.lower()).strip()

        # Sort triggers longest-first so multi-word concepts match before single tokens
        trigger_entries: list[tuple[str, str, dict[str, Any]]] = []
        for key, cdef in concepts.items():
            for trig in cdef.get("triggers") or []:
                trigger_entries.append((trig.lower(), key, cdef))
        trigger_entries.sort(key=lambda item: len(item[0]), reverse=True)

        matched_keys: list[str] = []
        consumed = [False] * len(norm_title)

        for trig, key, _cdef in trigger_entries:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(trig)}(?![a-z0-9])")
            for m in pat.finditer(norm_title):
                if any(consumed[m.start():m.end()]):
                    continue
                for idx in range(m.start(), m.end()):
                    consumed[idx] = True
                if key not in matched_keys:
                    matched_keys.append(key)

        remaining_chars = [
            ch if not consumed[i] else " "
            for i, ch in enumerate(norm_title)
        ]
        remaining_text = "".join(remaining_chars)
        remaining_tokens = TOKEN_RE.findall(remaining_text)

        hard_tokens: list[str] = []
        soft_tokens: list[str] = []
        for tok in remaining_tokens:
            if tok in stopwords:
                continue
            if tok in soft_modifiers:
                if tok not in soft_tokens:
                    soft_tokens.append(tok)
            else:
                if tok not in hard_tokens:
                    hard_tokens.append(tok)

        # Promote soft modifiers if there are not enough hard constraints
        if not matched_keys and not hard_tokens and soft_tokens:
            hard_tokens = list(soft_tokens)
            soft_tokens = []
        elif not matched_keys and len(hard_tokens) == 1 and soft_tokens:
            hard_tokens.extend(soft_tokens[:2])
            soft_tokens = soft_tokens[2:]

        boolean_clauses: list[str] = []
        crossref_parts: list[str] = []
        scholar_clauses: list[str] = []
        concept_groups = []
        anchor_terms = []

        for key in matched_keys:
            cdef = concepts[key]
            expansion = sanitize_openalex_query(cdef.get("expansion") or "")
            if expansion:
                boolean_clauses.append(expansion)
                scholar_clauses.append(expansion)
            anchors = [a.lower() for a in (cdef.get("anchor_terms") or []) if a]
            if anchors:
                concept_groups.append(anchors)
                for a in anchors:
                    if a not in anchor_terms:
                        anchor_terms.append(a)
                crossref_parts.extend(anchors[:2])

        for tok in hard_tokens:
            safe_tok = sanitize_openalex_query(tok)
            if not safe_tok:
                continue
            boolean_clauses.append(f'"{safe_tok}"')
            scholar_clauses.append(safe_tok)
            crossref_parts.append(safe_tok)
            concept_groups.append([tok])
            if tok not in anchor_terms:
                anchor_terms.append(tok)

        if not boolean_clauses:
            fallback = sanitize_openalex_query(plan_title) or "geophysics"
            boolean_clauses.append(f'"{fallback}"')
            scholar_clauses.append(fallback)
            crossref_parts.append(fallback)
            anchor_terms.append(fallback.lower())

        openalex_boolean = sanitize_openalex_query(" AND ".join(boolean_clauses))
        crossref_query = " ".join(dict.fromkeys(crossref_parts))
        scholar_query = " ".join(scholar_clauses)

        result = self._finalize_compiled(
            plan_id=plan_id,
            title=plan_title,
            openalex_boolean=openalex_boolean,
            crossref_query=crossref_query,
            scholar_query=scholar_query,
            concept_groups=concept_groups,
            anchor_terms=anchor_terms,
            soft_terms=soft_tokens,
        )
        self._compiled_cache[cache_key] = result
        return result

    @staticmethod
    def _finalize_compiled(
        plan_id: str,
        title: str,
        openalex_boolean: str,
        crossref_query: str,
        scholar_query: str,
        concept_groups: list[list[str]],
        anchor_terms: list[str],
        soft_terms: list[str],
    ) -> CompiledPlan:
        since_year = max(2020, date.today().year - 1)
        scholar_url = (
            f"https://scholar.google.com/scholar?q={quote_plus(scholar_query)}"
            f"&as_ylo={since_year}&scisbd=1"
        )
        web_url = f"https://www.google.com/search?q={quote_plus(scholar_query + ' journal paper')}"
        return CompiledPlan(
            plan_id=plan_id,
            title=title,
            openalex_boolean=openalex_boolean,
            crossref_query=crossref_query,
            scholar_query=scholar_query,
            google_scholar_url=scholar_url,
            google_web_url=web_url,
            concept_groups=concept_groups,
            anchor_terms=anchor_terms,
            soft_terms=soft_terms,
        )

    def matches_plan(self, title: str, abstract: str, compiled: CompiledPlan) -> tuple[bool, bool, bool, list[str]]:
        """Check whether a paper matches every concept group of a compiled plan.

        Returns (matched, hit_in_title, hit_in_abstract, matched_terms).
        """
        if not compiled.concept_groups:
            return False, False, False, []

        title_l = (title or "").lower()
        abs_l = (abstract or "").lower()
        combined = f"{title_l}\n{abs_l}"

        matched_terms: list[str] = []
        hit_title = False
        hit_abstract = False

        for group in compiled.concept_groups:
            group_hit = False
            for term in group:
                pat = _phrase_pattern(term)
                m_title = pat.search(title_l)
                m_abs = pat.search(abs_l)
                if m_title or m_abs:
                    group_hit = True
                    if m_title:
                        hit_title = True
                    if m_abs:
                        hit_abstract = True
                    if term not in matched_terms:
                        matched_terms.append(term)
            if not group_hit:
                # Strict check failed in combined text
                if not any(_phrase_pattern(t).search(combined) for t in group):
                    return False, False, False, []

        return True, hit_title, hit_abstract, matched_terms

    def extract_domain_keywords(self, text: str) -> set[str]:
        """Extract canonical geophysics terms present in a text block."""
        text_l = (text or "").lower()
        found: set[str] = set()
        concepts = self.synonyms.get("concepts") or {}
        for _key, cdef in concepts.items():
            for term in cdef.get("anchor_terms") or []:
                if _phrase_pattern(term).search(text_l):
                    found.add(term.lower())
        return found

    @staticmethod
    def _recency_score(pub_date: str | None, reference_date: date | None = None) -> float:
        if not pub_date:
            return 4.0
        ref = reference_date or date.today()
        parsed: date | None = None
        for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
            try:
                parsed = datetime.strptime(pub_date[:10], fmt).date()
                break
            except ValueError:
                continue
        if parsed is None:
            return 4.0
        days_ago = max(0, (ref - parsed).days)
        if days_ago <= 7:
            return 32.0
        if days_ago <= 14:
            return 27.0
        if days_ago <= 30:
            return 22.0
        if days_ago <= 60:
            return 15.0
        if days_ago <= 120:
            return 9.0
        if days_ago <= 365:
            return 4.0
        return 0.0

    @staticmethod
    def _normalize_name(name: str) -> str:
        return re.sub(r"[^a-z0-9\s]", " ", (name or "").lower()).strip()

    def _matches_author(self, paper: dict[str, Any], researcher: dict[str, Any]) -> bool:
        """Check whether a paper belongs to a followed researcher."""
        res_id = researcher.get("id")
        for r in paper.get("match_reasons") or []:
            if r.get("type") == "researcher" and r.get("id") == res_id:
                return True

        res_oal_ids = {i.split("/")[-1] for i in (researcher.get("openalex_ids") or []) if i}
        paper_oal_ids = {i.split("/")[-1] for i in (paper.get("author_ids") or []) if i}
        if res_oal_ids and paper_oal_ids and (res_oal_ids & paper_oal_ids):
            return True

        res_name = self._normalize_name(researcher.get("name") or "")
        if not res_name:
            return False
        tokens = res_name.split()
        if len(tokens) < 2:
            return False

        paper_authors = [self._normalize_name(a) for a in (paper.get("authors") or [])]
        name_hit = any(
            all(tok in pa.split() for tok in tokens)
            for pa in paper_authors
        )
        if not name_hit:
            return False

        aff_hint = (researcher.get("affiliation_hint") or "").strip().lower()
        # Require affiliation verification for common/unlinked names when openalex_ids is empty
        if not res_oal_ids and aff_hint:
            affs = " ".join(paper.get("author_affiliations") or []).lower()
            return aff_hint in affs

        return True

    @staticmethod
    def _matches_journal(paper: dict[str, Any], journal: dict[str, Any]) -> bool:
        p_issn = (paper.get("issn") or "").strip().lower()
        j_issn = (journal.get("issn") or "").strip().lower()
        if p_issn and j_issn and p_issn == j_issn:
            return True

        p_journal = re.sub(r"[^a-z0-9]+", " ", (paper.get("journal") or "").lower()).strip()
        if not p_journal:
            return False

        for field_name in ("name", "short_name"):
            j_val = re.sub(r"[^a-z0-9]+", " ", (journal.get(field_name) or "").lower()).strip()
            if j_val and p_journal == j_val:
                return True
        return False

    def score_paper(
        self,
        paper: dict[str, Any],
        plans: list[dict[str, Any]],
        researchers: list[dict[str, Any]],
        journals: list[dict[str, Any]],
        seed_keywords: set[str] | None = None,
        reference_date: date | None = None,
    ) -> tuple[float, list[dict[str, Any]], list[str]]:
        """Compute deterministic relevance score (5-99), structured reasons, and matched terms."""
        title = paper.get("title") or ""
        abstract = paper.get("abstract") or ""
        combined_l = f"{title}\n{abstract}".lower()

        reasons: list[dict[str, Any]] = []
        seen_reason_keys: set[tuple[str, str]] = set()
        matched_terms: list[str] = []

        def add_reason(rtype: str, label: str, rid: str = "") -> None:
            key = (rtype, rid or label)
            if key not in seen_reason_keys:
                seen_reason_keys.add(key)
                entry: dict[str, Any] = {"type": rtype, "label": label}
                if rid:
                    entry["id"] = rid
                reasons.append(entry)

        # Preserve explicit suggestion provenance from collectors
        had_suggested = False
        for existing_r in paper.get("match_reasons") or []:
            if existing_r.get("type") == "suggested":
                had_suggested = True
                add_reason("suggested", existing_r.get("label") or "Suggested For You", existing_r.get("id") or "")

        score = self._recency_score(paper.get("pub_date"), reference_date=reference_date)

        # 1. Research Plan scoring
        best_plan_pts = 0.0
        plan_hits = 0
        for plan in plans:
            if not plan.get("enabled", True):
                continue
            compiled = self.compile_plan(
                plan_title=plan.get("title") or "",
                custom_query=plan.get("custom_query") or "",
                plan_id=plan.get("id") or "",
            )
            ok, hit_title, hit_abs, terms = self.matches_plan(title, abstract, compiled)
            if ok:
                plan_hits += 1
                pts = (28.0 if hit_title else 0.0) + (17.0 if hit_abs else 0.0)
                if pts == 0.0:
                    pts = 20.0
                boost_pool = list(plan.get("boost_terms") or []) + list(compiled.soft_terms)
                boost_pts = 0.0
                for bt in boost_pool:
                    if bt and _phrase_pattern(bt).search(combined_l):
                        boost_pts += 3.0
                        if bt.lower() not in matched_terms:
                            matched_terms.append(bt.lower())
                pts += min(12.0, boost_pts)
                best_plan_pts = max(best_plan_pts, min(45.0, pts))
                add_reason("plan", plan.get("title") or "Research Plan", plan.get("id") or "")
                for t in terms:
                    if t not in matched_terms:
                        matched_terms.append(t)

        if plan_hits >= 2:
            best_plan_pts = min(48.0, best_plan_pts + 4.0)
        score += best_plan_pts

        # 2. Followed Researcher scoring
        researcher_hit = False
        for res in researchers:
            if not res.get("enabled", True):
                continue
            if self._matches_author(paper, res):
                researcher_hit = True
                add_reason("researcher", res.get("name") or "Researcher", res.get("id") or "")
        if researcher_hit:
            score += 35.0

        # 3. Top Journal scoring
        journal_hit = False
        for journal in journals:
            if not journal.get("enabled", True):
                continue
            if self._matches_journal(paper, journal):
                journal_hit = True
                label = journal.get("short_name") or journal.get("name") or "Journal"
                add_reason("journal", label, journal.get("id") or "")
                break
        if journal_hit:
            score += 12.0

        # 4. Personal Starred / Seed concept overlap
        seed_pts = 0.0
        if seed_keywords:
            for kw in seed_keywords:
                if kw and _phrase_pattern(kw).search(combined_l):
                    seed_pts += 6.0
                    if kw not in matched_terms:
                        matched_terms.append(kw)
                    if seed_pts >= 18.0:
                        break
        score += min(18.0, seed_pts)

        # Surface high-matching top-journal discoveries in "For You"
        if journal_hit and (plan_hits > 0 or seed_pts >= 12.0) and not had_suggested:
            add_reason("suggested", "Journal Pick")

        # Penalize non-journal repository deposits and conference abstract dumps
        journal_l = (paper.get("journal") or "").lower()
        if any(tok in journal_l for tok in NOISY_SOURCE_TOKENS):
            score -= 20.0

        clamped = round(max(5.0, min(99.0, score)), 1)
        return clamped, reasons, matched_terms

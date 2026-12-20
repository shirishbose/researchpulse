"""Extractive scientific Key Finding helper for feature cards and article rows."""

from __future__ import annotations

import re

LEADING_LABEL_RE = re.compile(
    r"^(?:plain\s+language\s+summary|abstract|summary)\s*[:.\-–—]?\s*",
    re.IGNORECASE,
)

ABBREV_RE = re.compile(
    r"\b(et al|fig|figs|eq|eqs|e\.g|i\.e|vs|ca|dr|prof|no|mw|km|ma|yr|m\.y)\.",
    re.IGNORECASE,
)

DISCOVERY_CUE_RE = re.compile(
    r"\b("
    r"here we|we show|we find|we present|we demonstrate|we image|we observe|"
    r"we propose|we constrain|we identify|we report|we document|"
    r"our results|our model|our findings|results show|results reveal|"
    r"results indicate|results suggest|reveals? that|demonstrates? that|"
    r"indicates? that|suggests? that|tomography (?:shows|reveals|images)|"
    r"evidence (?:for|of)|we conclude"
    r")\b",
    re.IGNORECASE,
)

QUANT_CUE_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:km|ma|myr|gpa|hz|m/s|km/s|mm/yr|%|°)\b|\bq_?(?:lg|0|c)?\b)",
    re.IGNORECASE,
)

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")
PLACEHOLDER = "\u0000"


def _split_sentences(text: str) -> list[str]:
    protected = ABBREV_RE.sub(lambda m: m.group(0)[:-1] + PLACEHOLDER, text)
    parts = [p.replace(PLACEHOLDER, ".").strip() for p in SENTENCE_SPLIT_RE.split(protected)]
    return [p for p in parts if len(p) >= 25]


def _truncate_clean(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}…"


def extract_key_finding(
    abstract: str,
    matched_terms: list[str] | None = None,
    max_chars: int = 270,
) -> str:
    """Extract the most informative 1-2 scientific finding sentences from an abstract."""
    raw = re.sub(r"\s+", " ", (abstract or "")).strip()
    if not raw:
        return ""
    raw_l = raw.lower()
    if raw_l.startswith("publication date:") and "source:" in raw_l and "author(s):" in raw_l:
        return ""
    raw = LEADING_LABEL_RE.sub("", raw).strip()
    if not raw:
        return ""

    sentences = _split_sentences(raw)
    if not sentences:
        return _truncate_clean(raw, max_chars)

    terms_l = [t.strip().lower() for t in (matched_terms or []) if t and len(t.strip()) >= 2]
    scored: list[tuple[float, int, str]] = []

    for idx, sent in enumerate(sentences):
        sent_l = sent.lower()
        score = 0.0
        has_cue = bool(DISCOVERY_CUE_RE.search(sent))
        if has_cue:
            score += 5.0
        term_hits = sum(1 for t in set(terms_l) if t in sent_l)
        score += min(7.5, term_hits * 2.5)
        if QUANT_CUE_RE.search(sent):
            score += 1.5
        if idx == 0 and len(sentences) >= 3 and not has_cue:
            score -= 1.5
        scored.append((score, -idx, sent))

    scored.sort(reverse=True)
    best_score, neg_idx, best_sent = scored[0]
    best_idx = -neg_idx

    # If best sentence is short, append the following sentence if it fits cleanly
    if len(best_sent) < 145 and best_idx + 1 < len(sentences):
        combined = f"{best_sent} {sentences[best_idx + 1]}"
        if len(combined) <= max_chars + 25:
            return _truncate_clean(combined, max_chars)

    return _truncate_clean(best_sent, max_chars)

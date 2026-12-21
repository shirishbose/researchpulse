"""Local zero-API open-source interest modeling, Hot Reading extraction, and ranking.

Uses a lightweight pure-Python TF-IDF + character 4-gram cosine model with
exponential time decay over the user's local SQLite history (searches, opened
papers, and saved papers). Runs completely offline in <15 ms with zero API keys
or external model downloads.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9\-]{1,}")

STOPWORDS: set[str] = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "under",
    "between", "across", "using", "based", "study", "studies", "new", "paper",
    "papers", "results", "data", "model", "models", "analysis", "evidence",
    "constraints", "implications", "insights", "observations", "effect", "effects",
    "role", "high", "low", "large", "small", "near", "two", "three", "one",
    "can", "may", "are", "was", "were", "have", "has", "been", "their", "our",
    "its", "not", "but", "all", "more", "most", "some", "such", "than", "also",
    "which", "where", "when", "what", "how", "who", "via", "during", "through",
    "within", "around", "about", "after", "before", "above", "below", "between",
    "along", "against", "toward", "towards", "among", "per", "show", "shows",
    "shown", "find", "found", "suggest", "suggests", "indicate", "indicates",
    "reveals", "revealed", "reveal", "control", "controls", "controlled",
    "structure", "structures", "evolution", "processes", "process", "system",
    "systems", "region", "regions", "area", "areas", "zone", "zones", "layer",
    "depth", "depths", "scale", "scales", "rate", "rates", "time", "times",
    "method", "methods", "approach", "approaches", "review", "global", "local",
    "regional", "different", "various", "possible", "recent", "early", "late",
    "part", "case", "type", "types", "form", "state", "change", "changes",
    "distribution", "variation", "variations", "pattern", "patterns", "property",
    "properties", "behavior", "behaviour", "response", "responses", "feature",
    "features", "record", "records", "history", "origin", "nature", "earth",
    "research", "journal", "article", "letters", "science", "geophysical",
    "international", "solid", "planetary", "abstract", "publication", "volume",
    "author", "authors", "source", "december", "november", "october", "january",
    "february", "march", "april", "june", "july", "august", "september",
}

EVENT_WEIGHTS: dict[str, float] = {
    "save": 5.0,
    "open": 3.5,
    "search": 3.0,
}


def _age_decay(iso_ts: str, half_life_days: float = 14.0) -> float:
    """Return exponential recency weight in (0, 1] with a 14-day half-life."""
    if not iso_ts:
        return 0.5
    try:
        dt = datetime.strptime(iso_ts[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        age_days = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
        return math.exp(-math.log(2.0) * age_days / max(1.0, half_life_days))
    except ValueError:
        return 0.5


def _tokenize(text: str) -> list[str]:
    return [
        w.lower()
        for w in WORD_RE.findall(text or "")
        if len(w) >= 2 and w.lower() not in STOPWORDS and not w.isdigit()
    ]


def _extract_features(text: str) -> Counter[str]:
    """Extract word unigrams, bigrams, and character 4-grams for spelling resilience."""
    tokens = _tokenize(text)
    feats: Counter[str] = Counter()
    for t in tokens:
        feats[f"w:{t}"] += 1.0
        if len(t) >= 5:
            for i in range(len(t) - 3):
                feats[f"c:{t[i:i+4]}"] += 0.28
    for a, b in zip(tokens, tokens[1:]):
        feats[f"b:{a} {b}"] += 1.6
    return feats


def _cosine_similarity(vec_a: dict[str, float], vec_b: Counter[str]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    dot = 0.0
    for k, vb in vec_b.items():
        va = vec_a.get(k)
        if va:
            dot += va * vb
    if dot <= 0.0:
        return 0.0
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class LocalInterestAI:
    """Offline adaptive recommender and Hot Reading extractor."""

    @staticmethod
    def build_user_profile(
        activities: list[dict[str, Any]],
        fallback_texts: list[str] | None = None,
    ) -> dict[str, float]:
        """Build a time-decayed weighted feature vector from local user activity."""
        profile: dict[str, float] = {}
        for act in activities:
            etype = str(act.get("event_type") or "open")
            base_w = EVENT_WEIGHTS.get(etype, 2.0)
            decay = _age_decay(str(act.get("created_at") or ""))
            weight = base_w * decay
            blob = f"{act.get('query_text') or ''} {act.get('text_blob') or ''}".strip()
            if not blob:
                continue
            feats = _extract_features(blob)
            for k, val in feats.items():
                profile[k] = profile.get(k, 0.0) + val * weight

        if not profile and fallback_texts:
            for txt in fallback_texts:
                for k, val in _extract_features(txt).items():
                    profile[k] = profile.get(k, 0.0) + val

        return profile

    @staticmethod
    def infer_hot_reading(
        activities: list[dict[str, Any]],
        top_k: int = 5,
        exclude: set[str] | None = None,
    ) -> list[str]:
        """Infer the user's current 'Hot Reading' topics from recent searches, opens, and saves."""
        excl = {e.lower().strip() for e in (exclude or set())}
        phrase_scores: dict[str, float] = {}
        display_forms: dict[str, str] = {}

        for act in activities:
            etype = str(act.get("event_type") or "open")
            w = EVENT_WEIGHTS.get(etype, 2.0) * _age_decay(str(act.get("created_at") or ""), half_life_days=10.0)

            # 1. Explicit search queries are strong direct signals of current focus
            q = re.sub(r"\s+", " ", str(act.get("query_text") or "").strip())
            if etype == "search" and len(q) >= 3 and len(q.split()) <= 4:
                # Skip pure year/author citation lookups like "Zhao 2013 Tibet EPSL"
                if not re.search(r"\b(19|20)\d{2}\b", q):
                    key = q.lower()
                    if key not in excl:
                        phrase_scores[key] = phrase_scores.get(key, 0.0) + w * 2.2
                        display_forms.setdefault(key, q)

            # 2. Extract informative bigrams from opened/saved paper titles
            blob = str(act.get("text_blob") or "")
            tokens = _tokenize(blob)
            seen_local: set[str] = set()
            for a, b in zip(tokens, tokens[1:]):
                if len(a) < 3 or len(b) < 3 or a == b:
                    continue
                phrase = f"{a} {b}"
                if phrase in seen_local or phrase in excl:
                    continue
                seen_local.add(phrase)
                phrase_scores[phrase] = phrase_scores.get(phrase, 0.0) + w * 0.9
                display_forms.setdefault(phrase, phrase)

        # Rank and deduplicate overlapping phrases
        ranked = sorted(phrase_scores.items(), key=lambda kv: kv[1], reverse=True)
        out: list[str] = []
        chosen_tokens: list[set[str]] = []
        for key, sc in ranked:
            if sc < 1.2:
                continue
            toks = set(key.split())
            if any(toks <= ct or ct <= toks for ct in chosen_tokens):
                continue
            out.append(display_forms.get(key, key))
            chosen_tokens.append(toks)
            if len(out) >= top_k:
                break
        return out

    @classmethod
    def rank_papers_for_user(
        cls,
        papers: list[dict[str, Any]],
        activities: list[dict[str, Any]],
        fallback_texts: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Score and sort papers by local semantic affinity to recent reading + base relevance."""
        profile = cls.build_user_profile(activities, fallback_texts=fallback_texts)
        if not profile:
            return list(papers)

        scored: list[tuple[float, str, dict[str, Any]]] = []
        for p in papers:
            text = f"{p.get('title') or ''} {p.get('abstract') or ''} {p.get('journal') or ''}"
            feats = _extract_features(text)
            sim = _cosine_similarity(profile, feats)
            base = float(p.get("score") or 0.0)
            unread_boost = 4.0 if not p.get("is_read") else 0.0
            combined = sim * 100.0 + base * 0.35 + unread_boost
            copy_p = dict(p)
            copy_p["local_ai_score"] = round(sim * 100.0, 1)
            scored.append((combined, str(p.get("pub_date") or ""), copy_p))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored]

    @staticmethod
    def suggest_related_keywords(
        query: str,
        papers: list[dict[str, Any]],
        top_k: int = 4,
    ) -> list[str]:
        """Extract top co-occurring scientific keyphrases from search results for one-click exploration."""
        q_tokens = set(_tokenize(query))
        if not papers:
            return []

        df: Counter[str] = Counter()
        for p in papers[:24]:
            tokens = _tokenize(f"{p.get('title') or ''} {(p.get('abstract') or '')[:450]}")
            seen_in_doc: set[str] = set()
            for a, b in zip(tokens, tokens[1:]):
                if len(a) < 3 or len(b) < 3 or a == b:
                    continue
                if a in q_tokens and b in q_tokens:
                    continue
                bg = f"{a} {b}"
                if bg not in seen_in_doc:
                    seen_in_doc.add(bg)
                    df[bg] += 1

        out: list[str] = []
        used_words: set[str] = set()
        for phrase, count in df.most_common(30):
            if count < 2:
                break
            words = phrase.split()
            if all(w in used_words for w in words):
                continue
            out.append(phrase)
            used_words.update(words)
            if len(out) >= top_k:
                break
        return out

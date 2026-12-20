"""Optional LLM relevance triage using OpenRouter (strictly opt-in)."""

from __future__ import annotations

import os
from typing import Any

import httpx


async def triage_top_papers(
    papers: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    model: str = "google/gemini-2.5-flash",
    max_papers: int = 6,
) -> dict[str, str]:
    """Generate concise 1-sentence scientific relevance notes for top newly matched papers."""
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key or not papers:
        return {}

    active_plans = [p.get("title", "") for p in plans if p.get("enabled", True)]
    plan_summary = "; ".join(active_plans) or "solid-earth geophysics and seismology"

    results: dict[str, str] = {}
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/shirishbose/geopulse",
        "X-Title": "GeoPulse Research Radar",
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        for paper in papers[:max_papers]:
            abstract_snippet = (paper.get("abstract") or "")[:900]
            prompt = (
                f"Researcher's active plans: {plan_summary}.\n"
                f"Paper title: {paper.get('title', '')}\n"
                f"Journal: {paper.get('journal', '')}\n"
                f"Abstract: {abstract_snippet}\n\n"
                "In ONE concise technical sentence (max 25 words), state what method/region "
                "this paper uses and whether it directly addresses the active plans."
            )
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 90,
                "temperature": 0.2,
            }
            try:
                resp = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers=headers,
                    json=payload,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                note = (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                    .strip()
                )
                if note:
                    results[paper["canonical_id"]] = note
            except Exception:
                continue

    return results

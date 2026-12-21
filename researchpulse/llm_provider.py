"""Bring-Your-Own-Key (BYOK) & Local Ollama AI provider support for ResearchPulse.

Supports:
  - local  : Built-in offline TF-IDF + char n-gram LocalInterestAI (default, zero API)
  - gemini : Google Gemini API (free API key tier via aistudio.google.com/apikey)
  - openai : OpenAI ChatGPT API (platform.openai.com/api-keys)
  - claude : Anthropic Claude API (console.anthropic.com/settings/keys)
  - grok   : xAI Grok API (console.x.ai)
  - ollama : Local open-source LLM via Ollama (http://localhost:11434, zero API)
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import httpx

AI_PROVIDERS: dict[str, dict[str, Any]] = {
    "local": {
        "label": "Built-in Local AI (Free, Offline, No Key)",
        "default_model": "tfidf-char4-local",
        "models": ["tfidf-char4-local"],
        "key_url": "",
        "help": (
            "Runs 100% offline using local TF-IDF + character n-gram behavioral modeling. "
            "No login, no API key, and zero daily limits."
        ),
    },
    "gemini": {
        "label": "Google Gemini (Free API Key with Google Account)",
        "default_model": "gemini-2.5-flash",
        "models": [
            "gemini-2.5-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.5-pro",
            "gemini-flash-latest",
        ],
        "key_url": "https://aistudio.google.com/apikey",
        "help": (
            "Click 'Get Key ↗' to sign into your Google account at Google AI Studio, "
            "click 'Create API key' (free tier, no credit card required), and paste it below."
        ),
    },
    "openai": {
        "label": "OpenAI (GPT)",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
        "key_url": "https://platform.openai.com/api-keys",
        "help": "Click 'Get Key ↗', create an OpenAI API key from your account, and paste it below.",
    },
    "claude": {
        "label": "Anthropic (Claude)",
        "default_model": "claude-3-5-haiku-latest",
        "models": ["claude-3-5-haiku-latest", "claude-sonnet-4-0"],
        "key_url": "https://console.anthropic.com/settings/keys",
        "help": "Click 'Get Key ↗', create an Anthropic API key from your console, and paste it below.",
    },
    "grok": {
        "label": "xAI (Grok)",
        "default_model": "grok-3-mini",
        "models": ["grok-3-mini", "grok-3"],
        "key_url": "https://console.x.ai",
        "help": "Click 'Get Key ↗', create an xAI API key from your Grok console, and paste it below.",
    },
    "ollama": {
        "label": "Local Ollama (Free Open-Source LLM, Offline)",
        "default_model": "qwen2.5:3b",
        "models": ["qwen2.5:3b", "llama3.2:3b", "gemma3:4b", "mistral:7b"],
        "key_url": "https://ollama.com",
        "help": (
            "Runs free open-source LLMs locally on your computer (e.g. 'ollama run qwen2.5:3b'). "
            "No API key or cloud quota required."
        ),
    },
}


def get_provider_config(settings: dict[str, Any] | None) -> dict[str, str]:
    s = settings or {}
    provider = str(s.get("ai_provider") or "local").strip().lower()
    if provider not in AI_PROVIDERS:
        provider = "local"
    meta = AI_PROVIDERS[provider]
    model = str(s.get("ai_model") or "").strip() or meta["default_model"]
    if provider == "gemini":
        model = re.sub(r"^models/", "", model)
        if model in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-pro"):
            model = meta["default_model"]
    api_key = str(s.get("ai_api_key") or "").strip()
    base_url = str(s.get("ai_base_url") or "http://localhost:11434").strip().rstrip("/")
    return {
        "provider": provider,
        "model": model,
        "api_key": api_key,
        "base_url": base_url,
    }


async def _discover_gemini_model(client: httpx.AsyncClient, api_key: str) -> str:
    """Query Gemini /v1beta/models to auto-select an available generateContent Flash model."""
    try:
        resp = await client.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
        )
        if resp.status_code != 200:
            return ""
        models = resp.json().get("models") or []
        valid: list[str] = []
        for m in models:
            methods = m.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            name = re.sub(r"^models/", "", str(m.get("name") or "").strip())
            if name:
                valid.append(name)
        for pref in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-2.5-pro"):
            if pref in valid:
                return pref
        for name in valid:
            if "gemini" in name and "flash" in name and "tts" not in name and "image" not in name:
                return name
        return valid[0] if valid else ""
    except Exception:
        return ""


async def call_llm_text(
    prompt: str,
    provider: str,
    api_key: str = "",
    model: str = "",
    base_url: str = "http://localhost:11434",
    timeout: float = 8.0,
) -> tuple[bool, str]:
    """Send a short text prompt to the chosen BYOK or Ollama provider."""
    prov = (provider or "local").strip().lower()
    if prov == "local":
        return True, "Built-in Local AI is active (offline, zero API)."

    meta = AI_PROVIDERS.get(prov)
    if not meta:
        return False, f"Unknown AI provider: {prov}"
    mdl = (model or "").strip() or meta["default_model"]

    if prov != "ollama" and not (api_key or "").strip():
        return False, f"No API key configured for {meta['label']}."

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            if prov == "gemini":
                clean_mdl = re.sub(r"^models/", "", mdl).strip()
                key = api_key.strip()
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": 180},
                }
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{quote(clean_mdl, safe='-._')}:generateContent?key={quote(key, safe='')}"
                )
                resp = await client.post(url, json=payload)
                if resp.status_code in (400, 404):
                    alt = await _discover_gemini_model(client, key)
                    if alt and alt != clean_mdl:
                        clean_mdl = alt
                        url = (
                            f"https://generativelanguage.googleapis.com/v1beta/models/"
                            f"{quote(clean_mdl, safe='-._')}:generateContent?key={quote(key, safe='')}"
                        )
                        resp = await client.post(url, json=payload)
                if resp.status_code != 200:
                    return False, f"Gemini ({clean_mdl}) HTTP {resp.status_code}: {resp.text[:160]}"
                data = resp.json()
                cands = data.get("candidates") or []
                parts = (((cands[0] if cands else {}).get("content") or {}).get("parts") or [])
                txt = "".join(str(p.get("text") or "") for p in parts).strip()
                return (bool(txt), f"[{clean_mdl}] {txt}" if txt else "Empty response from Gemini.")

            if prov in ("openai", "grok"):
                endpoint = (
                    "https://api.openai.com/v1/chat/completions"
                    if prov == "openai"
                    else "https://api.x.ai/v1/chat/completions"
                )
                resp = await client.post(
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {api_key.strip()}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": mdl,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.1,
                        "max_tokens": 180,
                    },
                )
                if resp.status_code != 200:
                    return False, f"{prov.upper()} HTTP {resp.status_code}: {resp.text[:160]}"
                choices = resp.json().get("choices") or []
                txt = str(((choices[0] if choices else {}).get("message") or {}).get("content") or "").strip()
                return (bool(txt), txt or f"Empty response from {prov.upper()}.")

            if prov == "claude":
                resp = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": api_key.strip(),
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": mdl,
                        "max_tokens": 180,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                if resp.status_code != 200:
                    return False, f"Claude HTTP {resp.status_code}: {resp.text[:160]}"
                blocks = resp.json().get("content") or []
                txt = "".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text").strip()
                return (bool(txt), txt or "Empty response from Claude.")

            if prov == "ollama":
                root = (base_url or "http://localhost:11434").strip().rstrip("/")
                resp = await client.post(
                    f"{root}/api/chat",
                    json={
                        "model": mdl,
                        "messages": [{"role": "user", "content": prompt}],
                        "stream": False,
                    },
                )
                if resp.status_code != 200:
                    return False, f"Ollama HTTP {resp.status_code}: {resp.text[:160]}"
                txt = str((resp.json().get("message") or {}).get("content") or "").strip()
                return (bool(txt), txt or "Empty response from Ollama.")
    except Exception as exc:
        return False, f"Connection error: {exc}"

    return False, "Unsupported provider."


async def test_provider_connection(
    provider: str,
    api_key: str = "",
    model: str = "",
    base_url: str = "http://localhost:11434",
) -> tuple[bool, str]:
    """Quick connectivity check for the Setup > AI Provider dialog."""
    ok, msg = await call_llm_text(
        "Reply with exactly: OK",
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
        timeout=10.0,
    )
    if ok:
        return True, f"Connected ({provider}): {msg[:80]}"
    return False, msg


async def rewrite_natural_query(raw_query: str, settings: dict[str, Any] | None) -> str:
    """Use configured BYOK/Ollama LLM to clean messy/natural-language queries into concise search terms.

    Returns the original query unchanged if provider is 'local' or on any error.
    """
    cfg = get_provider_config(settings)
    if cfg["provider"] == "local":
        return raw_query
    if cfg["provider"] != "ollama" and not cfg["api_key"]:
        return raw_query

    prompt = (
        "Convert this academic literature search into a concise, spelling-corrected search query "
        "(author surname, year, journal abbreviation if mentioned, and key scientific terms; max 8 words). "
        "Return ONLY JSON: {\"query\": \"...\"}\n"
        f"Input: {raw_query}"
    )
    ok, txt = await call_llm_text(
        prompt,
        provider=cfg["provider"],
        api_key=cfg["api_key"],
        model=cfg["model"],
        base_url=cfg["base_url"],
        timeout=4.5,
    )
    if not ok or not txt:
        return raw_query
    m = re.search(r"\{.*?\}", txt, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(0))
            cleaned = re.sub(r"\s+", " ", str(obj.get("query") or "").strip())
            if cleaned and len(cleaned) <= 120:
                return cleaned
        except Exception:
            pass
    return raw_query

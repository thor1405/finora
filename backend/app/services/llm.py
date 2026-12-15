"""Optional language-model adapters for the copilot.

FINORA works fully without any model: the copilot answers from deterministic
tools. A model is used only when BOTH an administrator configured a provider
(FINORA_LLM_PROVIDER) AND the user turned on "external AI processing" consent.
Only the question and the already-computed, aggregated facts are sent: no
transaction notes, account numbers or document contents.

Providers:
  * anthropic          – Claude via the official ``anthropic`` SDK (PAID API;
                         ``pip install anthropic``; key from FINORA_LLM_API_KEY)
  * openai_compatible  – any self-hosted OpenAI-compatible endpoint (e.g. a
                         local Ollama server at FINORA_LLM_BASE_URL)
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.core.config import get_settings

log = logging.getLogger("finora.llm")

SYSTEM = (
    "You are FINORA's money copilot. Answer the user's question using ONLY the facts provided in JSON. "
    "Never invent numbers, merchants or dates. If the facts don't answer the question, say what is missing. "
    "Keep it under 120 words, plain language, amounts exactly as given. Clearly separate facts from estimates. "
    "You give general information, not regulated financial advice. You cannot move money or contact anyone."
)
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"


def status() -> dict[str, Any]:
    s = get_settings()
    provider = s.llm_provider
    if provider == "anthropic":
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return {"provider": provider, "available": False, "reason": "Install the `anthropic` package to use Claude.", "paid": True}
        return {"provider": provider, "available": bool(s.llm_api_key), "model": s.llm_model or DEFAULT_ANTHROPIC_MODEL, "paid": True,
                "reason": None if s.llm_api_key else "FINORA_LLM_API_KEY is not set."}
    if provider == "openai_compatible":
        return {"provider": provider, "available": bool(s.llm_base_url and s.llm_model), "model": s.llm_model, "paid": None,
                "reason": None if s.llm_base_url and s.llm_model else "Set FINORA_LLM_BASE_URL and FINORA_LLM_MODEL."}
    return {"provider": "none", "available": False, "reason": "No AI provider configured; answers come from FINORA's built-in tools.",
            "paid": False}


def _anthropic(question: str, facts: dict[str, Any]) -> str | None:
    import anthropic

    s = get_settings()
    client = anthropic.Anthropic(api_key=s.llm_api_key, timeout=30.0)
    user_content = f"Question: {question}\n\nFacts (JSON):\n{json.dumps(facts, default=str, sort_keys=True)}"
    try:
        response = client.beta.messages.create(
            model=s.llm_model or DEFAULT_ANTHROPIC_MODEL,
            max_tokens=2000,
            system=SYSTEM,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": user_content}],
        )
    except anthropic.AuthenticationError:
        log.error("Anthropic rejected the configured API key")
        return None
    except anthropic.RateLimitError:
        log.warning("Anthropic rate limit reached; using built-in answer")
        return None
    except anthropic.APIStatusError as exc:
        log.warning("Anthropic API error %s", exc.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("Could not reach Anthropic; using built-in answer")
        return None
    if response.stop_reason == "refusal":
        return None
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    return text or None


def _openai_compatible(question: str, facts: dict[str, Any]) -> str | None:
    s = get_settings()
    headers = {"Authorization": f"Bearer {s.llm_api_key}"} if s.llm_api_key else {}
    body = {"model": s.llm_model, "temperature": 0.2, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Question: {question}\n\nFacts (JSON):\n{json.dumps(facts, default=str, sort_keys=True)}"},
    ]}
    try:
        r = httpx.post(s.llm_base_url.rstrip("/") + "/chat/completions", json=body, headers=headers, timeout=30.0)
        r.raise_for_status()
        return (r.json()["choices"][0]["message"]["content"] or "").strip() or None
    except (httpx.HTTPError, KeyError, ValueError, IndexError):
        log.warning("OpenAI-compatible endpoint failed; using built-in answer")
        return None


def phrase(question: str, facts: dict[str, Any]) -> tuple[str | None, str]:
    """Return (text, provider) or (None, 'local') when no model is usable."""
    st = status()
    if not st["available"]:
        return None, "local"
    text = _anthropic(question, facts) if st["provider"] == "anthropic" else _openai_compatible(question, facts)
    return (text, st["provider"]) if text else (None, "local")

"""Gemini LLM client with multi-key failover via OpenAI-compatible endpoint."""
from __future__ import annotations

from openai import OpenAI
from .config import load_api_keys, DEFAULT_MODEL, BASE_URL


def _call(messages: list[dict], system: str, model: str, api_keys: list[str]) -> str:
    if not api_keys:
        raise RuntimeError(
            "No Gemini API keys configured. "
            "Set GEMINI_API_KEY1..GEMINI_API_KEY5 in your .env file."
        )

    oai_messages = []
    if system:
        oai_messages.append({"role": "system", "content": system})
    oai_messages.extend(messages)

    last_exc: Exception | None = None
    for i, key in enumerate(api_keys, start=1):
        try:
            client = OpenAI(api_key=key, base_url=BASE_URL)
            response = client.chat.completions.create(
                model=model,
                messages=oai_messages,
            )
            return response.choices[0].message.content or ""
        except Exception as exc:
            last_exc = exc
            continue

    raise RuntimeError(
        f"All {len(api_keys)} Gemini API key(s) failed. Last error: {last_exc}"
    )


def generate(prompt: str, system: str = "", model: str = DEFAULT_MODEL) -> str:
    """Send a single prompt to Gemini, return the full text response.

    Args:
        prompt: the user message
        system: optional system instruction
        model: model name (default: gemini-2.5-flash)

    Returns:
        The model's text response.
    """
    keys = load_api_keys()
    messages = [{"role": "user", "content": prompt}]
    return _call(messages, system, model, keys)


def generate_with_history(
    messages: list[dict],
    system: str = "",
    model: str = DEFAULT_MODEL,
) -> str:
    """Multi-turn generation. Messages use OpenAI format:
    [{"role": "user"/"assistant", "content": "..."}].

    Args:
        messages: conversation history
        system: optional system instruction
        model: model name

    Returns:
        The model's text response.
    """
    keys = load_api_keys()
    return _call(messages, system, model, keys)

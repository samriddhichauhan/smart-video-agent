"""Shared Mistral chat model factory."""

from __future__ import annotations

from core.config import get_settings
from core.exceptions import LLMError


def get_llm(temperature: float = 0, **options):
    """Return a configured ``ChatMistralAI`` instance. ``options`` are passed through.

    Raises ``ConfigurationError`` if ``MISTRAL_API_KEY`` is missing.
    """
    from langchain_mistralai import ChatMistralAI

    settings = get_settings()
    return ChatMistralAI(
        model=settings.mistral_model,
        mistral_api_key=settings.require_mistral_api_key(),
        temperature=temperature,
        **options,
    )


def require_text(text: str, what: str = "transcript") -> str:
    if not text or not text.strip():
        raise LLMError(f"The {what} is empty.")
    return text

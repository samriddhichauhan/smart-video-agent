"""Shared Mistral chat model factory."""

from __future__ import annotations

from core.config import get_settings
from core.exceptions import LLMError
from core.logging_config import get_logger

logger = get_logger(__name__)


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


def llm_error(exc: Exception, message: str) -> LLMError:
    """A user-friendly error for a failed call: ``message``, unless the request limit was hit."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    logger.warning("Model call failed: %s (HTTP status %s)", type(exc).__name__, status)
    if status == 429:
        return LLMError("The AI service is at its request limit. Wait a minute and try again.")
    return LLMError(message)


def require_text(text: str, what: str = "transcript") -> str:
    if not text or not text.strip():
        raise LLMError(f"The {what} is empty.")
    return text

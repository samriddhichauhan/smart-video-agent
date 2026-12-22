"""Structured logging setup with secret redaction."""

from __future__ import annotations

import logging
import os

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"

_SECRET_ENV_VARS = ("MISTRAL_API_KEY",)
_REDACTED = "***REDACTED***"


class SecretRedactingFilter(logging.Filter):
    """Replaces known secret values in log records with a placeholder."""

    def __init__(self, secrets: list[str] | None = None):
        super().__init__()
        if secrets is None:
            secrets = [os.getenv(name, "") for name in _SECRET_ENV_VARS]
        # Ignore empty/very short values to avoid redacting ordinary text.
        self._secrets = [s for s in secrets if s and len(s) >= 8]

    def filter(self, record: logging.LogRecord) -> bool:
        if not self._secrets:
            return True
        message = record.getMessage()
        redacted = message
        for secret in self._secrets:
            redacted = redacted.replace(secret, _REDACTED)
        if redacted != message:
            record.msg = redacted
            record.args = None
        return True


_configured = False


def setup_logging(level: str | None = None) -> None:
    """Configure root logging once. Safe to call repeatedly."""
    global _configured
    if _configured:
        return

    if level is None:
        from core.config import get_settings

        level = get_settings().log_level

    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(SecretRedactingFilter())

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.addHandler(handler)

    # Quiet down chatty third-party libraries.
    for noisy in ("httpx", "httpcore", "urllib3", "numba"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)

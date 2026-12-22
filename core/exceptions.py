"""Application exception hierarchy.

Every error raised on purpose by this project derives from
``VideoAssistantError`` so callers (CLI scripts, the Streamlit UI) can show a
friendly message for expected failures and log unexpected ones in full.
"""


class VideoAssistantError(Exception):
    """Base class for all expected application errors."""

    #: Message that is safe to show to an end user.
    user_message = "Something went wrong while processing your request."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.user_message)
        if message:
            self.user_message = message


class ConfigurationError(VideoAssistantError):
    """Missing or invalid configuration (env vars, binaries, API keys)."""


class InvalidURLError(VideoAssistantError):
    """The supplied URL is not an accepted YouTube video URL."""


class ProcessingLimitError(VideoAssistantError):
    """The input exceeds a configured processing limit."""


class AudioProcessingError(VideoAssistantError):
    """Downloading, converting or chunking audio failed."""


class TranscriptionError(VideoAssistantError):
    """Whisper failed to produce a transcript."""


class LLMError(VideoAssistantError):
    """A call to the language model (Mistral) failed."""

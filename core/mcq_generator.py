"""Multiple-choice quiz generation with Mistral."""

from __future__ import annotations

from core.config import get_settings
from core.exceptions import LLMError, VideoAssistantError
from core.llm import get_llm, require_text
from core.logging_config import get_logger

logger = get_logger(__name__)

MCQ_PROMPT = """
You are an expert teacher.

Generate 10 multiple-choice questions from the transcript.

Format:

Question:
A)
B)
C)
D)

Correct Answer:

Transcript:

{transcript}
"""


def generate_mcqs(transcript: str) -> str:
    require_text(transcript)

    limit = get_settings().max_mcq_input_chars
    if len(transcript) > limit:
        logger.warning(
            "Transcript has %d characters; using the first %d for MCQ generation",
            len(transcript), limit,
        )
        transcript = transcript[:limit]

    llm = get_llm()
    try:
        response = llm.invoke(MCQ_PROMPT.format(transcript=transcript))
    except VideoAssistantError:
        raise
    except Exception as exc:
        raise LLMError("Quiz generation failed.") from exc
    return response.content

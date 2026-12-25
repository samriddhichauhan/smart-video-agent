"""Map-reduce transcript summarization with Mistral."""

from __future__ import annotations

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_text_splitters import RecursiveCharacterTextSplitter

from core.config import get_settings
from core.exceptions import LLMError, ProcessingLimitError, VideoAssistantError
from core.llm import get_llm, llm_error, require_text
from core.logging_config import get_logger

logger = get_logger(__name__)

CHUNK_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert note-taking assistant."),
    ("human", "Summarize this transcript chunk:\n\n{chunk}"),
])

COMBINE_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        """
        You are an expert summarizer.

        Combine all chunk summaries into:

        1. Executive Summary
        2. Key Points
        3. Important Concepts
        4. Final Conclusion
        """,
    ),
    ("human", "{summary_text}"),
])

SIZED_COMBINE_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are an expert summarizer. Combine all chunk summaries into one summary of about {target_words} words. "
        "The length matters: stay within 15% of it. Cover the most important ideas first and leave out minor "
        "ones if space is short. Use short Markdown headings and bullet points only if they fit the length.",
    ),
    ("human", "{summary_text}"),
])


def split_transcript(transcript: str) -> list[str]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    return splitter.split_text(transcript)


def summarize_chunks(chunks: list[str]) -> list[str]:
    chain = CHUNK_PROMPT | get_llm() | StrOutputParser()
    summaries = []
    for i, chunk in enumerate(chunks, start=1):
        logger.info("Summarizing chunk %d/%d", i, len(chunks))
        try:
            summaries.append(chain.invoke({"chunk": chunk}))
        except Exception as exc:
            raise llm_error(exc, f"Summarizing chunk {i} failed.") from exc
    return summaries


def combine_summaries(chunk_summaries: list[str], target_words: int | None = None) -> str:
    prompt = SIZED_COMBINE_PROMPT.partial(target_words=str(target_words)) if target_words else COMBINE_PROMPT
    chain = prompt | get_llm() | StrOutputParser()
    try:
        return chain.invoke({"summary_text": "\n\n".join(chunk_summaries)})
    except Exception as exc:
        raise llm_error(exc, "Combining the chunk summaries failed.") from exc


def summarize_transcript(transcript: str, target_words: int | None = None) -> str:
    """Split, summarize each chunk, and combine into a final summary.

    Without ``target_words`` the summary has the standard four sections and no set length.
    """
    require_text(transcript)
    limit = get_settings().max_llm_input_chars
    if len(transcript) > limit:
        raise ProcessingLimitError(
            f"Transcript is {len(transcript):,} characters; the summary limit is {limit:,}."
        )

    chunks = split_transcript(transcript)
    logger.info("Created %d chunk(s) for summarization", len(chunks))
    try:
        return combine_summaries(summarize_chunks(chunks), target_words)
    except VideoAssistantError:
        raise
    except Exception as exc:
        raise LLMError("Summary generation failed.") from exc


def summarize_transcript_file(transcript_file: str, output_file: str = "summary.txt") -> str:
    with open(transcript_file, "r", encoding="utf-8") as file:
        transcript = file.read()

    final_summary = summarize_transcript(transcript)

    with open(output_file, "w", encoding="utf-8") as file:
        file.write(final_summary)

    logger.info("Summary saved as %s", output_file)
    return final_summary


if __name__ == "__main__":
    from core.logging_config import setup_logging

    setup_logging()
    print(summarize_transcript_file("transcript_test.txt"))

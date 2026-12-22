"""CLI: transcribe a YouTube video and save it to transcript.txt.

Usage: python main.py [YOUTUBE_URL]
"""

import sys

from core.exceptions import VideoAssistantError
from core.logging_config import get_logger, setup_logging
from core.pipeline import save_text, transcribe_youtube

DEFAULT_URL = "https://youtu.be/63Kr3HFECHM"

logger = get_logger("main")


def main() -> int:
    setup_logging()
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL

    try:
        transcript = transcribe_youtube(url)
    except VideoAssistantError as exc:
        logger.error("%s", exc.user_message)
        return 1

    save_text("transcript.txt", transcript)
    logger.info("Transcript saved to transcript.txt")
    print("\nFinal Transcript:\n")
    print(transcript)
    return 0


if __name__ == "__main__":
    sys.exit(main())

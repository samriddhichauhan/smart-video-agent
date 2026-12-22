"""CLI: translate a Hindi (or other non-English) YouTube video to English text."""

import sys

from core.exceptions import VideoAssistantError
from core.logging_config import get_logger, setup_logging
from core.pipeline import save_text, transcribe_youtube

logger = get_logger("translator")


def translate_hindi_video() -> int:
    setup_logging()
    video_url = sys.argv[1] if len(sys.argv) > 1 else input("Enter Hindi YouTube URL: ")

    try:
        transcript = transcribe_youtube(video_url, translate=True)
    except VideoAssistantError as exc:
        logger.error("%s", exc.user_message)
        return 1

    save_text("translated_output.txt", transcript)
    logger.info("Translation saved to translated_output.txt")
    print("\nFULL TRANSLATION:\n")
    print(transcript)
    return 0


if __name__ == "__main__":
    sys.exit(translate_hindi_video())

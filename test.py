"""Manual end-to-end smoke test (downloads a real video; needs network + FFmpeg).

Run with: python test.py
Automated unit tests live in tests/ and run with: pytest
"""

from core.logging_config import setup_logging
from core.pipeline import save_text
from core.transcriber import transcribe_chunks
from utils.audio_processor import process_audio_from_youtube

TEST_URL = "https://www.youtube.com/watch?v=qYNweeDHiyU"


def run_test():
    setup_logging()
    print("\n=== TEST STARTED ===\n")

    chunks = process_audio_from_youtube(TEST_URL)
    print("\nGenerated Chunks:")
    for chunk in chunks:
        print(chunk)

    transcript = transcribe_chunks(chunks)
    print("\nTranscript Preview:\n")
    print(transcript[:500])

    save_text("transcript_test.txt", transcript)
    print("\nTranscript saved as transcript_test.txt")
    print("\n=== TEST COMPLETE ===")


if __name__ == "__main__":
    run_test()

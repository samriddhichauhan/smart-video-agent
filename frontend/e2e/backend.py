"""Real FastAPI app for browser tests: real auth, database and job queue on a fresh
SQLite file. Only the slow, paid parts (yt-dlp, Whisper, Mistral) are replaced."""

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "frontend" / ".e2e" / "e2e.db"
sys.path.insert(0, str(ROOT))
DB.parent.mkdir(exist_ok=True)
for suffix in ("", "-wal", "-shm"):
    Path(f"{DB}{suffix}").unlink(missing_ok=True)
os.environ.update(
    DATABASE_URL=f"sqlite:///{DB.as_posix()}", APP_ENV="development", MEDIA_WORKERS="4", LLM_WORKERS="4",
    MAX_PENDING_JOBS="100", JWT_SECRET_KEY="browser-tests-only-secret-key-1234567890",
)

import uvicorn  # noqa: E402

from api.main import create_app  # noqa: E402
from api.services import VideoTranscription  # noqa: E402
from core.exceptions import AudioProcessingError, LLMError  # noqa: E402
from core.transcriber import Segment  # noqa: E402
from db import models  # noqa: E402,F401
from db.base import Base  # noqa: E402
from db.session import build_engine  # noqa: E402

LINES = ["Alright, so here we are, one of the elephants.",
         "The cool thing about these guys is that they have really long trunks.",
         "And that's cool.", "And that's pretty much all there is to say."]
QUIZ = "\n\n".join(
    f"Question: Test question {n}?\nA) Wrong {n}\nB) Right {n}\nC) Other {n}\nD) None {n}\nCorrect Answer: B" for n in (1, 2, 3)
)


class StubServices:
    whisper_model = "stub"
    llm_model = "stub"

    def transcribe_video(self, url, translate=False, report=lambda _: None):
        report("downloading")
        time.sleep(0.5)
        if "NODOWNLOAD1" in url:
            raise AudioProcessingError("Could not download this video.")
        report("translating" if translate else "transcribing")
        time.sleep(1.5)
        text = " ".join(LINES) + (" LLMFAIL" if "LLMFAILURE1" in url else "")
        segments = [Segment(i * 4.0, i * 4.0 + 4, line) for i, line in enumerate(LINES)]
        return VideoTranscription(text, segments, "en", {"title": "Me at the zoo", "duration_seconds": 19, "channel": "jawed"})

    def summarize(self, text):
        time.sleep(1)
        if "LLMFAIL" in text:
            raise LLMError("Summarizing chunk 1 failed.")
        return "## Executive Summary\n\nElephants have **long trunks**.\n\n<script>window.__xss = true</script>\n\n- First point\n- Second point"

    def generate_quiz(self, text):
        time.sleep(1)
        return QUIZ

    def readiness_checks(self):
        return {"ffmpeg": True, "mistral_api_key": True}


if __name__ == "__main__":
    engine = build_engine(os.environ["DATABASE_URL"])
    Base.metadata.create_all(engine)
    uvicorn.run(create_app(ai_services=StubServices(), engine=engine), host="127.0.0.1", port=8100, log_level="warning")

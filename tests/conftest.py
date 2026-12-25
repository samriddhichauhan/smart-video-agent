import math
import re
import time
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessageChunk

from core import config
from core.chat_with_video import VideoChat
from core.study_guide import StudyGuideContent
from core.transcriber import Segment
from core.transcript_index import TranscriptIndex

# Never let a test talk to a real API or database with real credentials.
SETTINGS_ENV_VARS = [
    "MISTRAL_API_KEY", "MISTRAL_MODEL", "WHISPER_MODEL", "FFMPEG_PATH",
    "EMBEDDING_MODEL", "VECTOR_DB_DIR", "DOWNLOAD_DIR", "MAX_VIDEO_DURATION_MINUTES", "CHUNK_LENGTH_MINUTES",
    "MAX_LLM_INPUT_CHARS", "MAX_MCQ_INPUT_CHARS", "SUBPROCESS_TIMEOUT_SECONDS",
    "LOG_LEVEL", "MEDIA_WORKERS", "LLM_WORKERS", "MAX_PENDING_JOBS",
    "MAX_ACTIVE_JOBS_PER_USER", "DATABASE_URL", "APP_ENV", "JWT_SECRET_KEY",
    "JWT_ISSUER", "ACCESS_TOKEN_MINUTES", "REFRESH_TOKEN_DAYS",
]

TEST_JWT_SECRET = "test-only-secret-key-that-is-long-enough-1234567890"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setenv("FFMPEG_PATH", "ffmpeg-test-binary")
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


@pytest.fixture
def set_env(monkeypatch):
    """Set env vars and refresh the cached settings."""
    def _set(**values):
        for key, value in values.items():
            monkeypatch.setenv(key, str(value))
        config.get_settings.cache_clear()
        return config.get_settings()
    return _set


# ---------------------------------------------------------------- API fixtures

VID = "dQw4w9WgXcQ"
URL = f"https://youtu.be/{VID}?si=tracking"
CANONICAL = f"https://www.youtube.com/watch?v={VID}"

QUIZ_TEXT = """Question: What is said first?
A) Goodbye
B) Hello
C) Nothing
D) Maybe
Correct Answer: B
Explanation: The speaker opens with hello.

Question: How many words?
A) One
B) Two
C) Five
D) Ten
Correct Answer: C
"""


class WordEmbeddings(Embeddings):
    """Bag-of-words vectors: texts sharing words are similar. No model download."""

    def embed_documents(self, texts):
        return [self.embed_query(t) for t in texts]

    def embed_query(self, text):
        vector = [0.0] * 512
        for word in re.findall(r"\w+", text.lower()):
            vector[zlib.crc32(word.encode()) % 512] += 1.0
        norm = math.sqrt(sum(x * x for x in vector))
        return [x / norm for x in vector] if norm else [1.0] + vector[1:]


class FakeLLM:
    """Replays ``reply`` in small pieces and records the prompts it was given."""

    def __init__(self):
        self.reply = "The video says hello world. [1]"
        self.error = None
        self.prompts = []

    def stream(self, messages):
        self.prompts.append(messages)
        for i in range(0, len(self.reply), 3):
            yield AIMessageChunk(content=self.reply[i:i + 3])
        if self.error:
            raise self.error


class FakeServices:
    """Stand-in for DefaultAIServices: no network, FFmpeg, Whisper or Mistral."""

    whisper_model = "fake-whisper"
    llm_model = "fake-llm"

    def __init__(self):
        import threading
        self.calls = []
        self.llm = FakeLLM()
        self.video_chat = VideoChat(TranscriptIndex(WordEmbeddings(), f"fake-{uuid.uuid4()}"), lambda: self.llm)
        self.gate = threading.Event()
        self.gate.set()             # open by default; close it to hold jobs in "running"
        self.fail_transcribe = None
        self.fail_summary = None
        self.fail_guide = None
        self.quiz_text = QUIZ_TEXT
        self.quiz_levels = []
        self.ready = {"ffmpeg": True, "mistral_api_key": True}

    def transcribe_video(self, url, translate=False, report=lambda s: None):
        from api.services import VideoTranscription
        self.calls.append(("transcribe", url, translate))
        report("downloading")
        assert self.gate.wait(5)
        if self.fail_transcribe:
            raise self.fail_transcribe
        report("transcribing")
        text = "hola mundo translated" if translate else "hello world from the video"
        return VideoTranscription(
            text=text,
            segments=[Segment(0.0, 1.5, text.split()[0]), Segment(1.5, 4.0, " ".join(text.split()[1:]))],
            language="en" if translate else "en",
            metadata={"title": "Test Video", "duration_seconds": 19, "channel": "Test Channel"},
        )

    def summarize(self, text, target_words=None):
        self.calls.append(("summarize", text, target_words) if target_words else ("summarize", text))
        assert self.gate.wait(5)
        if self.fail_summary:
            raise self.fail_summary
        return f"SUMMARY({len(text.split())} words)"

    def generate_quiz(self, text, difficulty="medium"):
        self.calls.append(("quiz", text))
        self.quiz_levels.append(difficulty)
        return self.quiz_text

    def generate_study_guide(self, segments, text):
        self.calls.append(("study_guide", text))
        if self.fail_guide:
            raise self.fail_guide
        return StudyGuideContent(
            chapters=[{"title": "Greeting", "start_seconds": s.start, "summary": f"About {s.text}."} for s in segments],
            takeaways=["Say hello."], notes=[{"heading": "Greetings", "points": ["Hello comes first."]}],
            definitions=[{"term": "World", "definition": "Everything."}],
            formulas=[{"name": "Energy", "formula": "E = mc²", "explanation": ""}],
            flashcards=[{"front": f"Question {i}?", "back": f"Answer {i}"} for i in (1, 2, 3)],
        )

    def readiness_checks(self):
        return dict(self.ready)


@pytest.fixture
def engine(tmp_path):
    """SQLite by default; set TEST_DATABASE_URL to run against an empty PostgreSQL database."""
    import os
    from db.base import Base
    from db import models  # noqa: F401
    from db.session import build_engine
    url = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    eng = build_engine(url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def session_factory(engine):
    from db.session import build_session_factory
    return build_session_factory(engine)


@pytest.fixture
def services():
    return FakeServices()


@pytest.fixture
def make_client(engine, session_factory, services):
    from fastapi.testclient import TestClient
    from api.jobs import JobManager
    from api.main import create_app

    clients, managers = [], []

    def _make(max_pending=20, max_per_user=10):
        manager = JobManager(session_factory, ThreadPoolExecutor(1), ThreadPoolExecutor(2),
                             max_pending_jobs=max_pending, max_active_jobs_per_user=max_per_user)
        client = TestClient(create_app(ai_services=services, job_manager=manager, engine=engine))
        client.__enter__()
        clients.append(client)
        managers.append(manager)
        return client

    yield _make
    services.gate.set()
    for c in clients:
        c.__exit__(None, None, None)
    # Let in-flight background jobs finish before the database is torn down.
    for m in managers:
        m.shutdown(wait=True)


@pytest.fixture
def client(make_client):
    return make_client()


class AuthedUser:
    def __init__(self, client, email, password, tokens, user):
        self.client, self.email, self.password = client, email, password
        self.tokens, self.user = tokens, user

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.tokens['access_token']}"}

    def _h(self, kw):
        return {**self.headers, **kw.pop("headers", {})}

    def get(self, path, **kw):
        return self.client.get(path, headers=self._h(kw), **kw)

    def post(self, path, **kw):
        return self.client.post(path, headers=self._h(kw), **kw)

    def delete(self, path, **kw):
        return self.client.delete(path, headers=self._h(kw), **kw)


def register_and_login(client, email, password="sup3r-secret-pw"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    user = r.json()
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return AuthedUser(client, email, password, r.json(), user)


@pytest.fixture
def alice(client):
    return register_and_login(client, "alice@example.com")


@pytest.fixture
def bob(client):
    return register_and_login(client, "bob@example.com")


def wait_for(user, job_id, timeout=5.0):
    deadline = time.time() + timeout
    body = None
    while time.time() < deadline:
        body = user.get(f"/api/v1/jobs/{job_id}").json()
        if body.get("status") in ("succeeded", "failed"):
            return body
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish: {body}")

"""API integration tests: real FastAPI app, real JobManager and thread pools,
fake AI services (no network, no FFmpeg, no Whisper, no Mistral)."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from api.jobs import JobManager
from api.main import create_app
from core.exceptions import AudioProcessingError, LLMError, ProcessingLimitError

VID = "dQw4w9WgXcQ"
URL = f"https://youtu.be/{VID}?si=tracking"
CANONICAL = f"https://www.youtube.com/watch?v={VID}"


class FakeServices:
    def __init__(self):
        self.calls = []
        self.gate = threading.Event()
        self.gate.set()             # open by default; tests can close it to hold jobs
        self.fail_transcribe = None
        self.fail_summary = None
        self.ready = {"ffmpeg": True, "mistral_api_key": True}

    def transcribe_video(self, url, translate=False, report=lambda s: None):
        self.calls.append(("transcribe", url, translate))
        report("downloading")
        assert self.gate.wait(5)
        if self.fail_transcribe:
            raise self.fail_transcribe
        report("transcribing")
        return "hola mundo translated" if translate else "hello world from the video"

    def summarize(self, text):
        self.calls.append(("summarize", text))
        if self.fail_summary:
            raise self.fail_summary
        return f"SUMMARY({len(text.split())} words)"

    def generate_quiz(self, text):
        self.calls.append(("quiz", text))
        return "Question: What?\nA) x\nCorrect Answer: A"

    def readiness_checks(self):
        return dict(self.ready)


def make_manager(max_pending=20, max_stored=200):
    return JobManager(
        ThreadPoolExecutor(1), ThreadPoolExecutor(2),
        max_pending_jobs=max_pending, max_stored_jobs=max_stored,
    )


@pytest.fixture
def services():
    return FakeServices()


@pytest.fixture
def client(services):
    app = create_app(ai_services=services, job_manager=make_manager())
    with TestClient(app) as c:
        yield c
    services.gate.set()


def wait_for(client, job_id, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/v1/jobs/{job_id}").json()
        if body["status"] in ("succeeded", "failed"):
            return body
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish: {body}")


# ---------- health ----------

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["version"]


def test_ready_ok(client):
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert body["checks"] == {"ffmpeg": True, "mistral_api_key": True}
    assert set(body["jobs"]) == {"queued", "running", "succeeded", "failed"}


def test_ready_not_ok(client, services):
    services.ready["ffmpeg"] = False
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["status"] == "not_ready"


def test_default_readiness_never_exposes_key(set_env):
    from api.services import DefaultAIServices
    set_env(MISTRAL_API_KEY="secret-value-should-not-leak")
    checks = DefaultAIServices().readiness_checks()
    assert checks["mistral_api_key"] is True
    assert "secret-value-should-not-leak" not in str(checks)


# ---------- transcription / translation ----------

def test_transcription_flow(client, services):
    r = client.post("/api/v1/transcriptions", json={"url": URL})
    assert r.status_code == 202
    accepted = r.json()
    job_id = accepted["job_id"]
    assert accepted["type"] == "transcription"
    assert accepted["status_url"] == f"/api/v1/jobs/{job_id}"
    assert r.headers["location"] == accepted["status_url"]

    status = wait_for(client, job_id)
    assert status["status"] == "succeeded"
    assert status["input"] == {"url": CANONICAL, "video_id": VID}
    assert status["available_results"] == ["transcript", "word_count"]
    assert status["started_at"] and status["finished_at"]

    result = client.get(accepted["result_url"]).json()
    assert result["result"]["transcript"] == "hello world from the video"
    assert result["result"]["word_count"] == 5
    assert result["result"]["summary"] is None
    # The worker received the normalized URL, never the raw input.
    assert services.calls == [("transcribe", CANONICAL, False)]


def test_translation_flow(client, services):
    job_id = client.post("/api/v1/translations", json={"url": URL}).json()["job_id"]
    wait_for(client, job_id)
    assert client.get(f"/api/v1/jobs/{job_id}/result").json()["result"]["transcript"] == "hola mundo translated"
    assert services.calls == [("transcribe", CANONICAL, True)]


def test_running_job_reports_stage_and_result_not_ready(client, services):
    services.gate.clear()
    job_id = client.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    deadline = time.time() + 5
    while client.get(f"/api/v1/jobs/{job_id}").json()["stage"] != "downloading":
        assert time.time() < deadline
        time.sleep(0.01)
    status = client.get(f"/api/v1/jobs/{job_id}").json()
    assert status["status"] == "running"

    r = client.get(f"/api/v1/jobs/{job_id}/result")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_not_ready"
    services.gate.set()
    assert wait_for(client, job_id)["status"] == "succeeded"


@pytest.mark.parametrize("url", [
    "https://vimeo.com/123",
    "not a url",
    "https://www.youtube.com/playlist?list=PL123",
    r"C:\Windows\win.ini",
    "",
])
def test_invalid_urls_rejected_without_creating_job(client, services, url):
    r = client.post("/api/v1/transcriptions", json={"url": url})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert err["details"][0]["field"] == "url"
    assert services.calls == []
    assert client.get("/api/v1/jobs").json()["jobs"] == []


def test_missing_and_extra_fields_rejected(client):
    assert client.post("/api/v1/transcriptions", json={}).status_code == 422
    r = client.post("/api/v1/transcriptions", json={"url": URL, "shell": "rm -rf /"})
    assert r.status_code == 422


def test_malformed_json(client):
    r = client.post("/api/v1/transcriptions", content="{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_failed_job_reports_error(client, services):
    services.fail_transcribe = AudioProcessingError("Could not download this video.")
    job_id = client.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    status = wait_for(client, job_id)
    assert status["status"] == "failed"
    assert status["error"] == {"code": "audio_processing_failed", "message": "Could not download this video.", "details": None}

    r = client.get(f"/api/v1/jobs/{job_id}/result")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_failed"


def test_duration_limit_failure_code(client, services):
    services.fail_transcribe = ProcessingLimitError("Video is 90 minutes long; the limit is 60 minutes.")
    job_id = client.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    assert wait_for(client, job_id)["error"]["code"] == "processing_limit_exceeded"


def test_unexpected_crash_hides_internals(client, services):
    services.fail_transcribe = RuntimeError("C:\\secret\\path traceback details")
    job_id = client.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    status = wait_for(client, job_id)
    assert status["error"]["code"] == "internal_error"
    assert "secret" not in status["error"]["message"]


# ---------- full video pipeline ----------

def test_video_pipeline_all_steps(client, services):
    r = client.post("/api/v1/videos", json={"url": URL, "summarize": True, "quiz": True})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    assert wait_for(client, job_id)["status"] == "succeeded"
    result = client.get(f"/api/v1/jobs/{job_id}/result").json()["result"]
    assert result["transcript"] == "hello world from the video"
    assert result["summary"] == "SUMMARY(5 words)"
    assert result["quiz"].startswith("Question:")
    assert [c[0] for c in services.calls] == ["transcribe", "summarize", "quiz"]


def test_video_pipeline_defaults(client, services):
    job_id = client.post("/api/v1/videos", json={"url": URL}).json()["job_id"]
    status = wait_for(client, job_id)
    assert status["input"]["summarize"] is True and status["input"]["quiz"] is False
    assert [c[0] for c in services.calls] == ["transcribe", "summarize"]


def test_video_pipeline_keeps_partial_results_on_failure(client, services):
    services.fail_summary = LLMError("Summary generation failed.")
    job_id = client.post("/api/v1/videos", json={"url": URL, "quiz": True}).json()["job_id"]
    status = wait_for(client, job_id)
    assert status["status"] == "failed"
    assert status["error"]["code"] == "llm_failed"
    assert "transcript" in status["available_results"]
    # The failed job's transcript can still feed a new quiz job.
    quiz = client.post("/api/v1/quizzes", json={"source_job_id": job_id})
    assert quiz.status_code == 202


# ---------- summaries / quizzes ----------

def test_summary_from_text(client, services):
    r = client.post("/api/v1/summaries", json={"transcript": "one two three"})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    wait_for(client, job_id)
    assert client.get(f"/api/v1/jobs/{job_id}/result").json()["result"]["summary"] == "SUMMARY(3 words)"
    assert client.get(f"/api/v1/jobs/{job_id}").json()["input"] == {"transcript_chars": 13}


def test_quiz_from_source_job(client, services):
    src = client.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    wait_for(client, src)
    job_id = client.post("/api/v1/quizzes", json={"source_job_id": src}).json()["job_id"]
    wait_for(client, job_id)
    assert services.calls[-1] == ("quiz", "hello world from the video")
    assert client.get(f"/api/v1/jobs/{job_id}").json()["input"]["source_job_id"] == src


@pytest.mark.parametrize("body", [
    {},
    {"transcript": "   "},
    {"transcript": "text", "source_job_id": "abc"},
])
def test_text_task_requires_exactly_one_input(client, body):
    r = client.post("/api/v1/summaries", json=body)
    assert r.status_code == 422
    assert "exactly one" in r.json()["error"]["message"]


def test_text_task_unknown_source_job(client):
    r = client.post("/api/v1/quizzes", json={"source_job_id": "does-not-exist"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "job_not_found"


def test_text_task_source_job_not_ready(client, services):
    services.gate.clear()
    src = client.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    r = client.post("/api/v1/summaries", json={"source_job_id": src})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_not_ready"
    services.gate.set()


def test_text_task_size_limit(client, services, set_env):
    set_env(MAX_LLM_INPUT_CHARS="10")
    r = client.post("/api/v1/summaries", json={"transcript": "x" * 11})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "processing_limit_exceeded"
    assert services.calls == []


# ---------- job listing / lookup / limits ----------

def test_unknown_job(client):
    for path in ("/api/v1/jobs/nope", "/api/v1/jobs/nope/result"):
        r = client.get(path)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "job_not_found"


def test_list_jobs_newest_first(client):
    ids = [client.post("/api/v1/summaries", json={"transcript": f"t{i}"}).json()["job_id"] for i in range(3)]
    for i in ids:
        wait_for(client, i)
    listed = [j["job_id"] for j in client.get("/api/v1/jobs?limit=2").json()["jobs"]]
    assert listed == [ids[2], ids[1]]
    assert client.get("/api/v1/jobs?limit=0").status_code == 422


def test_queue_full_returns_429(services):
    services.gate.clear()
    app = create_app(ai_services=services, job_manager=make_manager(max_pending=2))
    with TestClient(app) as c:
        assert c.post("/api/v1/transcriptions", json={"url": URL}).status_code == 202
        assert c.post("/api/v1/transcriptions", json={"url": URL}).status_code == 202
        r = c.post("/api/v1/transcriptions", json={"url": URL})
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "queue_full"
        services.gate.set()


def test_old_finished_jobs_evicted(services):
    app = create_app(ai_services=services, job_manager=make_manager(max_stored=3))
    with TestClient(app) as c:
        ids = []
        for i in range(5):
            ids.append(c.post("/api/v1/summaries", json={"transcript": f"t{i}"}).json()["job_id"])
            wait_for(c, ids[-1])
        assert len(c.get("/api/v1/jobs").json()["jobs"]) <= 4
        assert c.get(f"/api/v1/jobs/{ids[0]}").status_code == 404
        assert c.get(f"/api/v1/jobs/{ids[-1]}").status_code == 200


def test_unknown_route_uses_error_shape(client):
    r = client.get("/api/v1/nothing-here")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_handlers_do_not_block_on_processing(client, services):
    """Submission must return while the heavy work is still blocked."""
    services.gate.clear()
    start = time.time()
    r = client.post("/api/v1/videos", json={"url": URL})
    assert r.status_code == 202
    assert time.time() - start < 1.0
    services.gate.set()
    wait_for(client, r.json()["job_id"])


# ---------- OpenAPI ----------

def test_openapi_documents_all_endpoints(client):
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    for path in [
        "/health", "/ready", "/api/v1/videos", "/api/v1/transcriptions", "/api/v1/translations",
        "/api/v1/summaries", "/api/v1/quizzes", "/api/v1/jobs", "/api/v1/jobs/{job_id}",
        "/api/v1/jobs/{job_id}/result",
    ]:
        assert path in paths, path
    assert "202" in paths["/api/v1/videos"]["post"]["responses"]
    assert "ErrorResponse" in spec["components"]["schemas"]
    assert client.get("/docs").status_code == 200

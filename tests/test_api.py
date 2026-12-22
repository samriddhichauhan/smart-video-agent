"""API integration tests: real FastAPI app, real JobManager + thread pools,
SQLite test database, fake AI services."""

import time

import pytest

from conftest import CANONICAL, URL, VID, register_and_login, wait_for
from core.exceptions import AudioProcessingError, LLMError, ProcessingLimitError


# ---------- health ----------

def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_ok(client):
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert body["checks"] == {"database": True, "ffmpeg": True, "mistral_api_key": True}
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

def test_transcription_flow_persists_results(alice, services):
    r = alice.post("/api/v1/transcriptions", json={"url": URL})
    assert r.status_code == 202
    accepted = r.json()
    job_id = accepted["job_id"]
    assert accepted["type"] == "transcription"
    assert r.headers["location"] == accepted["status_url"] == f"/api/v1/jobs/{job_id}"

    status = wait_for(alice, job_id)
    assert status["status"] == "succeeded"
    assert status["input"] == {"url": CANONICAL, "video_id": VID, "translate": False}
    assert status["video_id"] and status["transcript_id"]

    result = alice.get(accepted["result_url"]).json()["result"]
    assert result["transcript"] == "hello world from the video"
    assert result["word_count"] == 5
    assert result["summary"] is None
    assert services.calls == [("transcribe", CANONICAL, False)]

    # Stored in the library with metadata and timestamped segments.
    video = alice.get(f"/api/v1/library/videos/{status['video_id']}").json()
    assert video["title"] == "Test Video" and video["duration_seconds"] == 19
    transcript = alice.get(f"/api/v1/library/transcripts/{status['transcript_id']}").json()
    assert [s["start_seconds"] for s in transcript["segments"]] == [0.0, 1.5]
    assert transcript["segments"][1]["text"] == "world from the video"
    assert transcript["model_name"] == "fake-whisper"


def test_same_video_twice_reuses_video_row(alice):
    ids = [alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"] for _ in range(2)]
    videos = {wait_for(alice, i)["video_id"] for i in ids}
    assert len(videos) == 1
    assert alice.get("/api/v1/library/videos").json()["total"] == 1
    assert len(alice.get(f"/api/v1/library/videos/{videos.pop()}/transcripts").json()) == 2


def test_translation_flow(alice, services):
    job_id = alice.post("/api/v1/translations", json={"url": URL}).json()["job_id"]
    status = wait_for(alice, job_id)
    assert alice.get(f"/api/v1/jobs/{job_id}/result").json()["result"]["transcript"] == "hola mundo translated"
    assert services.calls == [("transcribe", CANONICAL, True)]
    t = alice.get(f"/api/v1/library/transcripts/{status['transcript_id']}").json()
    assert t["is_translation"] is True


def test_running_job_reports_stage_and_result_not_ready(alice, services):
    services.gate.clear()
    job_id = alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    deadline = time.time() + 5
    while alice.get(f"/api/v1/jobs/{job_id}").json()["stage"] != "downloading":
        assert time.time() < deadline
        time.sleep(0.01)
    assert alice.get(f"/api/v1/jobs/{job_id}").json()["status"] == "running"
    r = alice.get(f"/api/v1/jobs/{job_id}/result")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_not_ready"
    services.gate.set()
    assert wait_for(alice, job_id)["status"] == "succeeded"


@pytest.mark.parametrize("url", [
    "https://vimeo.com/123", "not a url", "https://www.youtube.com/playlist?list=PL123",
    r"C:\Windows\win.ini", "",
])
def test_invalid_urls_rejected_without_creating_job(alice, services, url):
    r = alice.post("/api/v1/transcriptions", json={"url": url})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert err["details"][0]["field"] == "url"
    assert services.calls == []
    assert alice.get("/api/v1/jobs").json()["total"] == 0


def test_missing_and_extra_fields_rejected(alice):
    assert alice.post("/api/v1/transcriptions", json={}).status_code == 422
    assert alice.post("/api/v1/transcriptions", json={"url": URL, "shell": "rm -rf /"}).status_code == 422


def test_malformed_json(alice):
    r = alice.post("/api/v1/transcriptions", content="{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_failed_job_reports_error(alice, services):
    services.fail_transcribe = AudioProcessingError("Could not download this video.")
    job_id = alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    status = wait_for(alice, job_id)
    assert status["status"] == "failed"
    assert status["error"] == {"code": "audio_processing_failed", "message": "Could not download this video.", "details": None}
    r = alice.get(f"/api/v1/jobs/{job_id}/result")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_failed"


def test_duration_limit_failure_code(alice, services):
    services.fail_transcribe = ProcessingLimitError("Video is 90 minutes long; the limit is 60 minutes.")
    job_id = alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    assert wait_for(alice, job_id)["error"]["code"] == "processing_limit_exceeded"


def test_unexpected_crash_hides_internals(alice, services):
    services.fail_transcribe = RuntimeError("C:\\secret\\path traceback details")
    job_id = alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    status = wait_for(alice, job_id)
    assert status["error"]["code"] == "internal_error"
    assert "secret" not in status["error"]["message"]


# ---------- full video pipeline ----------

def test_video_pipeline_all_steps(alice, services):
    r = alice.post("/api/v1/videos", json={"url": URL, "summarize": True, "quiz": True})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    status = wait_for(alice, job_id)
    assert status["status"] == "succeeded"
    result = alice.get(f"/api/v1/jobs/{job_id}/result").json()["result"]
    assert result["transcript"] == "hello world from the video"
    assert result["summary"] == "SUMMARY(5 words)"
    assert result["quiz"].startswith("Question:")
    assert [c[0] for c in services.calls] == ["transcribe", "summarize", "quiz"]

    # Quiz text was parsed into structured questions, with answers hidden.
    quiz = alice.get(f"/api/v1/library/quizzes/{result['quiz_id']}").json()
    assert quiz["title"] == "Test Video"
    assert len(quiz["questions"]) == 2
    assert "correct_option" not in quiz["questions"][0]
    summary = alice.get(f"/api/v1/library/summaries/{result['summary_id']}").json()
    assert summary["video_id"] == status["video_id"]


def test_video_pipeline_defaults(alice, services):
    job_id = alice.post("/api/v1/videos", json={"url": URL}).json()["job_id"]
    status = wait_for(alice, job_id)
    assert status["input"]["summarize"] is True and status["input"]["quiz"] is False
    assert [c[0] for c in services.calls] == ["transcribe", "summarize"]


def test_video_pipeline_keeps_partial_results_on_failure(alice, services):
    services.fail_summary = LLMError("Summary generation failed.")
    job_id = alice.post("/api/v1/videos", json={"url": URL, "quiz": True}).json()["job_id"]
    status = wait_for(alice, job_id)
    assert status["status"] == "failed"
    assert status["error"]["code"] == "llm_failed"
    assert status["transcript_id"] is not None
    # The failed job's transcript can still feed a new quiz job.
    assert alice.post("/api/v1/quizzes", json={"source_job_id": job_id}).status_code == 202


# ---------- summaries / quizzes ----------

def test_summary_from_text(alice):
    r = alice.post("/api/v1/summaries", json={"transcript": "one two three"})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    status = wait_for(alice, job_id)
    assert alice.get(f"/api/v1/jobs/{job_id}/result").json()["result"]["summary"] == "SUMMARY(3 words)"
    assert status["input"] == {"transcript_chars": 13}
    assert status["video_id"] is None


def test_quiz_from_source_job_and_transcript_id(alice, services):
    src = wait_for(alice, alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"])
    j1 = alice.post("/api/v1/quizzes", json={"source_job_id": src["job_id"]}).json()["job_id"]
    j2 = alice.post("/api/v1/quizzes", json={"transcript_id": src["transcript_id"]}).json()["job_id"]
    for j in (j1, j2):
        status = wait_for(alice, j)
        assert status["status"] == "succeeded"
        assert status["video_id"] == src["video_id"]
    assert services.calls[-1] == ("quiz", "hello world from the video")


@pytest.mark.parametrize("body", [
    {}, {"transcript": "   "}, {"transcript": "text", "source_job_id": "00000000-0000-0000-0000-000000000000"},
])
def test_text_task_requires_exactly_one_input(alice, body):
    r = alice.post("/api/v1/summaries", json=body)
    assert r.status_code == 422
    assert "exactly one" in r.json()["error"]["message"]


def test_text_task_unknown_source_job(alice):
    r = alice.post("/api/v1/quizzes", json={"source_job_id": "00000000-0000-0000-0000-000000000000"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_text_task_source_job_not_ready(alice, services):
    services.gate.clear()
    src = alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    r = alice.post("/api/v1/summaries", json={"source_job_id": src})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_not_ready"
    services.gate.set()


def test_text_task_size_limit(alice, services, set_env):
    set_env(MAX_LLM_INPUT_CHARS="10")
    r = alice.post("/api/v1/summaries", json={"transcript": "x" * 11})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "processing_limit_exceeded"
    assert services.calls == []


# ---------- jobs: listing, limits, durability ----------

def test_unknown_job(alice):
    for job_id in ("nope", "00000000-0000-0000-0000-000000000000"):
        for path in (f"/api/v1/jobs/{job_id}", f"/api/v1/jobs/{job_id}/result"):
            r = alice.get(path)
            assert r.status_code == 404
            assert r.json()["error"]["code"] == "not_found"


def test_list_jobs_newest_first_with_paging(alice):
    ids = [alice.post("/api/v1/summaries", json={"transcript": f"t{i}"}).json()["job_id"] for i in range(3)]
    for i in ids:
        wait_for(alice, i)
    page = alice.get("/api/v1/jobs?limit=2").json()
    assert page["total"] == 3
    assert [j["job_id"] for j in page["items"]] == [ids[2], ids[1]]
    assert [j["job_id"] for j in alice.get("/api/v1/jobs?limit=2&offset=2").json()["items"]] == [ids[0]]
    assert alice.get("/api/v1/jobs?limit=0").status_code == 422


def test_global_queue_limit(make_client, services):
    c = make_client(max_pending=2)
    a = register_and_login(c, "a@example.com")
    b = register_and_login(c, "b@example.com")
    services.gate.clear()
    assert a.post("/api/v1/transcriptions", json={"url": URL}).status_code == 202
    assert b.post("/api/v1/transcriptions", json={"url": URL}).status_code == 202
    r = b.post("/api/v1/transcriptions", json={"url": URL})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "queue_full"
    services.gate.set()


def test_per_user_job_limit(make_client, services):
    c = make_client(max_per_user=1)
    a = register_and_login(c, "a@example.com")
    b = register_and_login(c, "b@example.com")
    services.gate.clear()
    assert a.post("/api/v1/transcriptions", json={"url": URL}).status_code == 202
    r = a.post("/api/v1/transcriptions", json={"url": URL})
    assert r.status_code == 429 and "limit 1" in r.json()["error"]["message"]
    # Another user is not blocked by Alice's jobs.
    assert b.post("/api/v1/transcriptions", json={"url": URL}).status_code == 202
    services.gate.set()


def test_interrupted_jobs_marked_failed_on_restart(make_client, services, session_factory):
    from api.jobs import JobManager
    from concurrent.futures import ThreadPoolExecutor
    c = make_client()
    a = register_and_login(c, "a@example.com")
    services.gate.clear()
    job_id = a.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"]
    # Simulate a new process starting while the job is still marked running.
    manager = JobManager(session_factory, ThreadPoolExecutor(1), ThreadPoolExecutor(1))
    assert manager.recover_interrupted() == 1
    status = a.get(f"/api/v1/jobs/{job_id}").json()
    assert status["status"] == "failed" and status["error"]["code"] == "interrupted"
    services.gate.set()


def test_unknown_route_uses_error_shape(client):
    r = client.get("/api/v1/nothing-here")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_handlers_do_not_block_on_processing(alice, services):
    services.gate.clear()
    start = time.time()
    r = alice.post("/api/v1/videos", json={"url": URL})
    assert r.status_code == 202
    assert time.time() - start < 1.0
    services.gate.set()
    wait_for(alice, r.json()["job_id"])


# ---------- OpenAPI ----------

def test_openapi_documents_all_endpoints(client):
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    for path in [
        "/health", "/ready", "/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/refresh",
        "/api/v1/auth/logout", "/api/v1/auth/logout-all", "/api/v1/auth/me",
        "/api/v1/videos", "/api/v1/transcriptions", "/api/v1/translations",
        "/api/v1/summaries", "/api/v1/quizzes", "/api/v1/jobs", "/api/v1/jobs/{job_id}",
        "/api/v1/jobs/{job_id}/result", "/api/v1/library/videos", "/api/v1/library/transcripts/{transcript_id}",
        "/api/v1/library/quizzes/{quiz_id}/attempts", "/api/v1/library/saved-videos", "/api/v1/chat/sessions",
    ]:
        assert path in paths, path
    assert "HTTPBearer" in spec["components"]["securitySchemes"]
    assert "ErrorResponse" in spec["components"]["schemas"]
    assert client.get("/docs").status_code == 200

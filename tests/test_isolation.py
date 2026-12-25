"""Proves user-specific data isolation: Bob can never read, modify, delete or
reference anything that belongs to Alice, and gets the same 404 he'd get for a
resource that doesn't exist (so ids can't be probed)."""

import uuid

import pytest

from conftest import URL, register_and_login, wait_for

PUBLIC = {
    ("GET", "/health"), ("GET", "/ready"),
    ("POST", "/api/v1/auth/register"), ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/refresh"),
}


@pytest.fixture
def alice_data(alice):
    """Alice owns one of everything."""
    job = wait_for(alice, alice.post("/api/v1/videos", json={"url": URL, "quiz": True, "study_guide": True}).json()["job_id"])
    assert job["status"] == "succeeded"
    saved = alice.post("/api/v1/library/saved-videos", json={"video_id": job["video_id"], "note": "mine"}).json()
    session = alice.post("/api/v1/chat/sessions", json={"video_id": job["video_id"]}).json()
    message = alice.post(f"/api/v1/chat/sessions/{session['id']}/messages", json={"content": "private question"}).json()
    attempt = alice.post(f"/api/v1/library/quizzes/{job['quiz_id']}/attempts", json={"answers": [1, 2]}).json()
    guide = alice.get(f"/api/v1/library/videos/{job['video_id']}/study-guides").json()[0]
    return {
        "flashcard_id": guide["flashcards"][0]["id"],
        "job_id": job["job_id"], "video_id": job["video_id"], "transcript_id": job["transcript_id"],
        "summary_id": job["summary_id"], "quiz_id": job["quiz_id"], "saved_id": saved["id"],
        "session_id": session["id"], "message_id": message["id"], "attempt_id": attempt["id"],
    }


READ_PATHS = [
    "/api/v1/jobs/{job_id}",
    "/api/v1/jobs/{job_id}/result",
    "/api/v1/library/videos/{video_id}",
    "/api/v1/library/videos/{video_id}/transcripts",
    "/api/v1/library/transcripts/{transcript_id}",
    "/api/v1/library/videos/{video_id}/study-guides",
    "/api/v1/library/videos/{video_id}/export?format=docx",
    "/api/v1/library/summaries/{summary_id}",
    "/api/v1/library/quizzes/{quiz_id}",
    "/api/v1/library/quizzes/{quiz_id}/attempts",
    "/api/v1/chat/sessions/{session_id}",
    "/api/v1/chat/sessions/{session_id}/messages",
]


@pytest.mark.parametrize("template", READ_PATHS)
def test_bob_cannot_read_alices_resources(alice, bob, alice_data, template):
    path = template.format(**alice_data)
    assert alice.get(path).status_code == 200          # it exists...
    r = bob.get(path)
    assert r.status_code == 404                         # ...but not for Bob
    assert r.json()["error"]["code"] == "not_found"
    # Identical to a resource that doesn't exist at all.
    fake = template.format(**{k: str(uuid.uuid4()) for k in alice_data})
    assert bob.get(fake).json() == {"error": {"code": "not_found", "message": r.json()["error"]["message"]}}


@pytest.mark.parametrize("template,check", [
    ("/api/v1/library/videos/{video_id}", "/api/v1/library/videos/{video_id}"),
    ("/api/v1/library/saved-videos/{saved_id}", "/api/v1/library/saved-videos"),
    ("/api/v1/chat/sessions/{session_id}", "/api/v1/chat/sessions/{session_id}"),
])
def test_bob_cannot_delete_alices_resources(alice, bob, alice_data, template, check):
    r = bob.delete(template.format(**alice_data))
    assert r.status_code == 404
    after = alice.get(check.format(**alice_data))
    assert after.status_code == 200
    if check.endswith("saved-videos"):
        assert after.json()["total"] == 1


def test_bob_cannot_write_into_alices_resources(alice, bob, alice_data):
    d = alice_data
    cases = [
        (f"/api/v1/chat/sessions/{d['session_id']}/messages", {"content": "injected"}),
        (f"/api/v1/library/quizzes/{d['quiz_id']}/attempts", {"answers": [1, 2]}),
        ("/api/v1/library/saved-videos", {"video_id": d["video_id"]}),
        ("/api/v1/chat/sessions", {"video_id": d["video_id"]}),
        ("/api/v1/summaries", {"transcript_id": d["transcript_id"]}),
        ("/api/v1/quizzes", {"transcript_id": d["transcript_id"]}),
        ("/api/v1/summaries", {"source_job_id": d["job_id"]}),
        ("/api/v1/quizzes", {"source_job_id": d["job_id"]}),
        ("/api/v1/study-guides", {"transcript_id": d["transcript_id"]}),
        (f"/api/v1/library/flashcards/{d['flashcard_id']}/reviews", {"rating": "easy"}),
    ]
    for path, body in cases:
        r = bob.post(path, json=body)
        assert r.status_code == 404, (path, body, r.status_code, r.text)

    # Nothing was created for Bob, and nothing changed for Alice.
    assert bob.get("/api/v1/jobs").json()["total"] == 0
    msgs = alice.get(f"/api/v1/chat/sessions/{d['session_id']}/messages").json()
    assert [m["content"] for m in msgs] == ["private question"]
    assert len(alice.get(f"/api/v1/library/quizzes/{d['quiz_id']}/attempts").json()) == 1


@pytest.mark.parametrize("path", [
    "/api/v1/jobs", "/api/v1/library/videos", "/api/v1/library/summaries",
    "/api/v1/library/quizzes", "/api/v1/library/saved-videos", "/api/v1/chat/sessions",
])
def test_lists_only_show_own_data(alice, bob, alice_data, path):
    assert alice.get(path).json()["total"] >= 1
    assert bob.get(path).json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_export_cannot_pull_in_another_users_results(alice, bob, alice_data):
    job = wait_for(bob, bob.post("/api/v1/videos", json={"url": URL, "quiz": True}).json()["job_id"])
    path = f"/api/v1/library/videos/{job['video_id']}/export?format=docx"
    assert bob.get(path).status_code == 200
    for name in ("summary_id", "quiz_id", "transcript_id"):
        assert bob.get(f"{path}&{name}={alice_data[name]}").status_code == 404


def test_progress_and_cached_results_are_per_user(alice, bob, alice_data, services):
    alice.post(f"/api/v1/library/flashcards/{alice_data['flashcard_id']}/reviews", json={"rating": "good"})
    mine = bob.get("/api/v1/library/progress").json()
    assert (mine["cards_total"], mine["quiz_attempts"], mine["streak_days"], mine["videos"]) == (0, 0, 0, [])
    # Alice translating the video doesn't give Bob a shortcut to her transcript.
    wait_for(alice, alice.post("/api/v1/translations", json={"url": URL}).json()["job_id"])
    theirs = wait_for(bob, bob.post("/api/v1/translations", json={"url": URL}).json()["job_id"])
    assert "cached" not in theirs["input"]
    assert alice.get("/api/v1/library/progress").json()["cards_total"] == 3


def test_same_youtube_video_is_separate_per_user(alice, bob, alice_data):
    job = wait_for(bob, bob.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"])
    assert job["video_id"] != alice_data["video_id"]
    assert bob.get("/api/v1/library/videos").json()["total"] == 1
    assert len(alice.get(f"/api/v1/library/videos/{alice_data['video_id']}/transcripts").json()) == 1


def test_bob_cannot_revoke_alices_refresh_token(alice, bob):
    assert bob.post("/api/v1/auth/logout", json={"refresh_token": alice.tokens["refresh_token"]}).status_code == 204
    r = alice.client.post("/api/v1/auth/refresh", json={"refresh_token": alice.tokens["refresh_token"]})
    assert r.status_code == 200


def test_deleting_a_user_video_cascades_only_their_data(alice, bob, alice_data):
    bob_job = wait_for(bob, bob.post("/api/v1/videos", json={"url": URL, "quiz": True}).json()["job_id"])
    assert alice.delete(f"/api/v1/library/videos/{alice_data['video_id']}").status_code == 204
    for template in READ_PATHS[2:]:
        if "{job_id}" in template:
            continue
        assert alice.get(template.format(**alice_data)).status_code == 404
    # Bob's copy is untouched.
    assert bob.get(f"/api/v1/library/videos/{bob_job['video_id']}").status_code == 200
    assert bob.get(f"/api/v1/library/quizzes/{bob_job['quiz_id']}").status_code == 200


def _all_routes(client):
    """Every API operation, read from the OpenAPI spec (works across FastAPI versions)."""
    for path, ops in client.get("/openapi.json").json()["paths"].items():
        for method in ops:
            yield method.upper(), path


def test_every_private_route_requires_authentication(client):
    """Guards against adding an endpoint and forgetting the auth dependency."""
    checked = 0
    for method, path in _all_routes(client):
        if (method, path) in PUBLIC:
            continue
        concrete = path
        for param in ("job_id", "video_id", "transcript_id", "summary_id", "quiz_id", "saved_id", "session_id", "flashcard_id"):
            concrete = concrete.replace("{" + param + "}", str(uuid.uuid4()))
        r = client.request(method, concrete, json={})
        assert r.status_code == 401, f"{method} {path} returned {r.status_code} without a token"
        assert r.headers.get("www-authenticate") == "Bearer"
        checked += 1
    assert checked >= 25


def test_public_routes_are_exactly_the_expected_ones(client):
    routes = set(_all_routes(client))
    assert PUBLIC <= routes
    assert len(routes - PUBLIC) >= 25  # everything else is private (checked above)

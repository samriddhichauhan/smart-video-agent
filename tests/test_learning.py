"""Learning features through the API: caching, quiz levels, study guides, revision, progress, export."""

import io
from datetime import datetime, timedelta, timezone

import pytest
from docx import Document
from pypdf import PdfReader
from sqlalchemy import update

from api.progress import build_progress
from conftest import URL, wait_for
from core.exceptions import LLMError
from db.models import Flashcard, FlashcardReview, QuizAttempt, Video

LIB = "/api/v1/library"


def run(user, path, **body):
    r = user.post(f"/api/v1/{path}", json=body)
    assert r.status_code == 202, r.text
    job = wait_for(user, r.json()["job_id"])
    assert job["status"] == "succeeded", job
    return job


@pytest.fixture
def source(alice, services):
    job = run(alice, "transcriptions", url=URL)
    services.calls.clear()
    return job


@pytest.fixture
def guide(alice, source):
    run(alice, "study-guides", transcript_id=source["transcript_id"])
    return alice.get(f"{LIB}/videos/{source['video_id']}/study-guides").json()[0]


# ---------------------------------------------------------------- caching

@pytest.mark.parametrize("path,options,result", [
    ("summaries", {}, "summary_id"), ("summaries", {"target_words": 100}, "summary_id"),
    ("quizzes", {"difficulty": "hard"}, "quiz_id"), ("study-guides", {}, "study_guide_id"),
])
def test_same_request_is_answered_from_storage(alice, services, source, path, options, result):
    body = {"transcript_id": source["transcript_id"], **options}
    first, second = run(alice, path, **body), run(alice, path, **body)
    assert len(services.calls) == 1
    assert second["input"]["cached"] is True and "cached" not in first["input"]
    assert second[result] == first[result] and second["video_id"] == source["video_id"]
    renewed = run(alice, path, **body, refresh=True)
    assert len(services.calls) == 2 and renewed[result] != first[result]
    assert run(alice, path, **body)[result] == renewed[result]


def test_different_options_are_different_results(alice, services, source):
    tid = source["transcript_id"]
    ids = {run(alice, "summaries", transcript_id=tid, **o)["summary_id"]
           for o in ({}, {"target_words": 100}, {"target_words": 101})}
    assert len(ids) == 3
    words = [s["target_words"] for s in alice.get(f"{LIB}/summaries").json()["items"]]
    assert sorted(words, key=str) == [100, 101, None]
    for level in ("easy", "medium", "hard"):
        run(alice, "quizzes", transcript_id=tid, difficulty=level)
    assert services.quiz_levels == ["easy", "medium", "hard"]


def test_identical_running_jobs_are_shared(alice, services, source):
    services.gate.clear()
    post = lambda **body: alice.post("/api/v1/summaries", json=body).json()["job_id"]
    tid = source["transcript_id"]
    a, b, other = post(transcript_id=tid), post(transcript_id=tid), post(transcript_id=tid, target_words=99)
    # Pasted texts of equal length are not the same request.
    c, d = post(transcript="abc"), post(transcript="xyz")
    services.gate.set()
    assert a == b and len({a, other, c, d}) == 4
    for job in (a, other, c, d):
        wait_for(alice, job)


def test_unreadable_quiz_is_not_reused(alice, services, source):
    good, services.quiz_text = services.quiz_text, "I can't do that."
    first = run(alice, "quizzes", transcript_id=source["transcript_id"])
    services.quiz_text = good
    assert run(alice, "quizzes", transcript_id=source["transcript_id"])["quiz_id"] != first["quiz_id"]


def test_translation_is_reused(alice, services, source):
    first, second = run(alice, "translations", url=URL), run(alice, "translations", url=URL)
    assert second["transcript_id"] == first["transcript_id"] and second["input"]["cached"]
    assert [c[2] for c in services.calls] == [True]
    assert run(alice, "translations", url=URL, refresh=True)["transcript_id"] != first["transcript_id"]


@pytest.mark.parametrize("path,extra", [
    ("summaries", {"target_words": 49}), ("summaries", {"target_words": 2001}), ("summaries", {"target_words": "many"}),
    ("quizzes", {"difficulty": "impossible"}), ("study-guides", {"transcript": "text"}),
])
def test_invalid_options_are_rejected(alice, services, source, path, extra):
    r = alice.post(f"/api/v1/{path}", json={"transcript_id": source["transcript_id"], **extra})
    assert r.status_code == 422 and services.calls == []


# ---------------------------------------------------------------- quizzes & study guides

def test_explanations_appear_only_after_answering(alice, source):
    quiz_id = run(alice, "quizzes", transcript_id=source["transcript_id"], difficulty="easy")["quiz_id"]
    quiz = alice.get(f"{LIB}/quizzes/{quiz_id}").json()
    assert quiz["difficulty"] == "easy" and "explanation" not in quiz["questions"][0]
    result = alice.post(f"{LIB}/quizzes/{quiz_id}/attempts", json={"answers": [0, None]}).json()
    assert [r["explanation"] for r in result["results"]] == ["The speaker opens with hello.", None]


def test_study_guide_contents(guide, source):
    assert guide["transcript_id"] == source["transcript_id"]
    assert [c["start_seconds"] for c in guide["chapters"]] == [0.0, 1.5]
    assert guide["formulas"][0]["formula"] == "E = mc²"
    assert [c["front"] for c in guide["flashcards"]] == ["Question 1?", "Question 2?", "Question 3?"]
    assert guide["flashcards"][0]["next_minutes"] == {"again": 10, "good": 1440, "easy": 4320}


def test_pipeline_can_write_the_study_guide(alice, services):
    job = run(alice, "videos", url=URL, summarize=False, study_guide=True)
    assert job["study_guide_id"] and [c[0] for c in services.calls] == ["transcribe", "study_guide"]


def test_failed_rewrite_keeps_the_old_guide(alice, services, guide, source):
    services.fail_guide = LLMError("The AI service is at its request limit.")
    r = alice.post("/api/v1/study-guides", json={"transcript_id": source["transcript_id"], "refresh": True})
    assert wait_for(alice, r.json()["job_id"])["error"]["code"] == "llm_failed"
    assert alice.get(f"{LIB}/videos/{source['video_id']}/study-guides").json()[0]["id"] == guide["id"]


def test_reviews_schedule_cards(alice, guide):
    card = guide["flashcards"][0]
    review = lambda rating: alice.post(f"{LIB}/flashcards/{card['id']}/reviews", json={"rating": rating})
    first = review("good").json()
    assert card["due"] and not first["due"]
    assert (first["box"], first["review_count"]) == (1, 1)
    due = datetime.fromisoformat(first["due_at"]) - datetime.now(timezone.utc)
    assert timedelta(hours=23) < due <= timedelta(days=1)
    assert review("easy").json()["due_at"] == first["due_at"]  # early practice
    assert review("again").json()["box"] == 0
    assert review("perfect").status_code == 422


# ---------------------------------------------------------------- progress

def test_progress_starts_empty(alice):
    p = alice.get(f"{LIB}/progress").json()
    assert (p["streak_days"], p["cards_total"], p["average_percent"], p["videos"], p["levels"]) == (0, 0, None, [], [])
    assert len(p["activity"]) == 14 and {d["cards"] + d["questions"] for d in p["activity"]} == {0}
    assert alice.get(f"{LIB}/progress?utc_offset_minutes=900").status_code == 422


def test_progress_counts_reviews_and_scores(alice, guide, source, session_factory):
    quiz_id = run(alice, "quizzes", transcript_id=source["transcript_id"], difficulty="hard")["quiz_id"]
    for answers in ([1, 2], [1, None]):  # 100% and 50%
        alice.post(f"{LIB}/quizzes/{quiz_id}/attempts", json={"answers": answers})
    alice.post(f"{LIB}/flashcards/{guide['flashcards'][0]['id']}/reviews", json={"rating": "good"})
    with session_factory() as db:
        db.execute(update(Flashcard).where(Flashcard.position == 1).values(box=4))
        db.commit()
    p = alice.get(f"{LIB}/progress").json()
    assert (p["streak_days"], p["cards_total"], p["cards_due"], p["cards_mastered"]) == (1, 3, 2, 1)
    assert (p["quiz_attempts"], p["average_percent"]) == (2, 75)
    assert p["activity"][-1]["cards"] == 1 and p["activity"][-1]["questions"] == 3
    assert p["levels"] == [{"difficulty": "hard", "attempts": 2, "average_percent": 75}]
    assert (p["videos"][0]["best_percent"], p["videos"][0]["cards_due"]) == (100, 2)

    # Replacing the cards keeps the history.
    run(alice, "study-guides", transcript_id=source["transcript_id"], refresh=True)
    p = alice.get(f"{LIB}/progress").json()
    assert p["activity"][-1]["cards"] == 1 and p["cards_due"] == 3


def test_streak_and_days_follow_the_users_time_zone(alice, session_factory):
    import uuid
    user_id = uuid.UUID(alice.user["id"])
    now = datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)  # already the 26th in India
    with session_factory() as db:
        for days in (0, 1, 2, 4):  # a gap before the fourth
            db.add(FlashcardReview(user_id=user_id, rating="good", created_at=now - timedelta(days=days)))
        db.commit()
        utc, india = build_progress(db, user_id, now), build_progress(db, user_id, now, 330)
        assert utc.streak_days == india.streak_days == 3
        assert (str(utc.activity[-1].date), str(india.activity[-1].date)) == ("2026-12-25", "2026-12-26")
        assert build_progress(db, user_id, now + timedelta(days=1)).streak_days == 3  # not broken until the day ends
        assert build_progress(db, user_id, now + timedelta(days=2)).streak_days == 0


# ---------------------------------------------------------------- export

def test_export_needs_something_to_export(alice, source):
    path = f"{LIB}/videos/{source['video_id']}/export"
    assert alice.get(f"{path}?format=pdf").status_code == 409
    assert alice.get(f"{path}?format=exe").status_code == 422
    assert alice.get(path).status_code == 422


def test_export_holds_the_whole_study_pack(alice, guide, source):
    tid = source["transcript_id"]
    old = run(alice, "summaries", transcript_id=tid, target_words=70)["summary_id"]
    run(alice, "summaries", transcript_id=tid)
    run(alice, "quizzes", transcript_id=tid)
    path = f"{LIB}/videos/{source['video_id']}/export"
    r = alice.get(f"{path}?format=pdf&summary_id={old}")
    assert r.headers["content-type"] == "application/pdf"
    assert "Test%20Video.pdf" in r.headers["content-disposition"]
    pdf = "".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    r = alice.get(f"{path}?format=docx&transcript_id={tid}")
    word = "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs)
    for text in (pdf, word):
        for expected in ("Test Video", "SUMMARY", "Say hello.", "0:01 Greeting", "Hello comes first.", "Everything.",
                         "E = mc²", "Answer 3", "Quiz (medium)", "B) Hello. The speaker opens with hello."):
            assert expected in text, expected

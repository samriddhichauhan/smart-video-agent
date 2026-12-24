"""Chat with Video: chunking, retrieval, streaming, grounding and access control.

Uses word-overlap embeddings and a scripted LLM. ``test_retrieval_eval.py`` covers
the real embedding model.
"""

import json
import uuid

import httpx
import pytest
from conftest import URL, WordEmbeddings, wait_for

from core.chat_with_video import NO_ANSWER, NOT_FOUND_TEXT, _normalize_citations, _StreamFilter
from core.grounding import is_grounded, sentences, unsupported_numbers
from core.transcriber import Segment
from core.transcript_index import TranscriptIndex, chunk_segments


def segs(*texts, step=10.0):
    return [Segment(i * step, (i + 1) * step, t) for i, t in enumerate(texts)]


# ---------------------------------------------------------------- chunking

def test_chunks_keep_times_and_overlap_by_one_segment():
    chunks = chunk_segments(segs("a" * 40, "b" * 40, "c" * 40, "d" * 40), max_chars=100)
    assert [(c.metadata["first"], c.metadata["last"]) for c in chunks] == [(0, 1), (1, 2), (2, 3)]
    assert [(c.metadata["start"], c.metadata["end"]) for c in chunks] == [(0, 20), (10, 30), (20, 40)]


def test_every_segment_is_covered_even_oversized_ones():
    chunks = chunk_segments(segs("short", "x" * 500, "short", "y" * 500, "end"), max_chars=100)
    covered = {i for c in chunks for i in range(c.metadata["first"], c.metadata["last"] + 1)}
    assert covered == {0, 1, 2, 3, 4}
    assert [c.metadata["chunk"] for c in chunks] == list(range(len(chunks)))


def test_transcript_without_segments_has_chunks_but_no_times():
    chunks = chunk_segments([], "word " * 300)
    assert len(chunks) > 1 and all(c.metadata["start"] == -1 for c in chunks)
    assert chunk_segments([], "") == []


# ---------------------------------------------------------------- vector store

@pytest.fixture
def index():
    return TranscriptIndex(WordEmbeddings(), f"t-{uuid.uuid4()}")


def test_search_never_crosses_users_or_transcripts(index):
    chunks = chunk_segments(segs("the secret password is swordfish"))
    index.ensure("alice", "t1", "v1", chunks)
    assert index.search("alice", "t1", "secret password", 5)
    # Even with the right transcript id, another user gets nothing.
    assert index.search("bob", "t1", "secret password", 5) == []
    assert index.search("alice", "t2", "secret password", 5) == []


def test_indexing_is_idempotent_repairs_partial_data_and_deletes(index):
    chunks = chunk_segments(segs(*[f"line number {i} " * 10 for i in range(6)]))
    index.ensure("alice", "t1", "v1", chunks[:2])  # as if interrupted
    index.ensure("alice", "t1", "v1", chunks)
    index.ensure("alice", "t1", "v1", chunks)
    assert len(index.search("alice", "t1", "line", 50)) == len(chunks)
    index.delete_video("bob", "v1")
    assert index.search("alice", "t1", "line", 50)
    index.delete_video("alice", "v1")
    assert index.search("alice", "t1", "line", 50) == []


def test_vectors_survive_a_restart(tmp_path):
    path = str(tmp_path / "vectors")
    TranscriptIndex(WordEmbeddings(), "m", path).ensure("a", "t", "v", chunk_segments(segs("hello there")))
    assert TranscriptIndex(WordEmbeddings(), "m", path).search("a", "t", "hello", 1)


# ---------------------------------------------------------------- hallucination checks

SOURCE = ["The bubbles appear after about twenty minutes near the window.", "Git was created in 2005."]


@pytest.mark.parametrize("answer,expected", [
    ("Bubbles appear after 20 minutes.", set()),
    ("Bubbles appear after twenty minutes.", set()),
    ("Bubbles appear after 45 minutes.", {45.0}),
    ("Bubbles appear after forty five minutes.", {45.0, 40.0}),
    ("Git was created in 1998. [2]", {1998.0}),
    ("1. Bubbles appear. [1]\n2. Git was created in 2005. [2]", set()),  # list and citation numbers don't count
])
def test_numbers_must_come_from_the_transcript(answer, expected):
    assert unsupported_numbers(answer, SOURCE) == expected


def test_spelled_out_numbers_match_digits():
    assert unsupported_numbers("It costs 1,250 and 300.", ["one thousand two hundred and fifty, three hundred"]) == set()


def test_numbers_are_not_judged_in_other_languages():
    assert unsupported_numbers("About 70 percent.", ["पृथ्वी का लगभग सत्तर प्रतिशत हिस्सा पानी से ढका हुआ है।"]) == set()


def test_grounding_needs_citations_and_similar_text():
    emb = WordEmbeddings()
    assert is_grounded("The bubbles appear after about twenty minutes. [1]", SOURCE, emb)
    assert not is_grounded("The bubbles appear after about twenty minutes.", SOURCE, emb)  # cites nothing
    assert not is_grounded("Napoleon lost the battle at Waterloo. [1]", SOURCE, emb)
    assert is_grounded("The bubbles appear after about twenty minutes. [1] The video does not say why.", SOURCE, emb)


def test_sentences_ignore_markup():
    assert sentences("- **Bubbles** appear very quickly [1]\n- ok") == ["Bubbles appear very quickly"]


def test_invented_citations_are_removed():
    assert _normalize_citations("a [1, 9] b [7] c [2][3]", 3) == "a [1] b  c [2][3]"


def test_stream_never_shows_the_marker_or_a_half_citation():
    f = _StreamFilter(2)
    assert [f.feed(p) for p in ("NO", "_ANS", "WER")] == ["", "", ""]
    f = _StreamFilter(2)
    assert [f.feed(p) for p in ("No", ", it isn't ", "[", "1", "].", " [5]")] == ["No", ", it isn't ", "", "", "[1].", " "]


# ---------------------------------------------------------------- API

def events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    parsed = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        parsed.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return parsed


@pytest.fixture
def chat(alice):
    job = wait_for(alice, alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"])
    session = alice.post("/api/v1/chat/sessions", json={"video_id": job["video_id"]}).json()
    return {**job, "path": f"/api/v1/chat/sessions/{session['id']}"}


def ask(user, chat, question, **extra):
    return user.post(f"{chat['path']}/ask", json={"question": question, **extra})


def test_answer_streams_then_is_stored_with_a_timestamp(alice, chat, services):
    services.llm.reply = "It says world from the video. [1]"
    got = events(ask(alice, chat, "What comes from the video?"))
    tokens = "".join(d["text"] for name, d in got if name == "token")
    assert len(got) > 3 and tokens == services.llm.reply
    name, done = got[-1]
    assert name == "done"
    # The excerpt starts at 0:00, but the cited line is the second one.
    assert done["answer"]["citations"] == [{"n": 1, "start_seconds": 1.5, "quote": "world from the video"}]
    assert done["answer"]["grounding"] == "grounded"

    stored = alice.get(f"{chat['path']}/messages").json()
    assert stored == [done["question"], done["answer"]]


def test_each_citation_points_at_its_own_line(services):
    lines = segs("two people change the same line", "git marks it with angle brackets",
                 "add the file again and commit")
    whole = chunk_segments(lines)
    overlapping = whole + chunk_segments(lines[1:])
    overlapping[1].metadata.update(first=1, last=2)
    text, citations = services.video_chat._cite_lines(
        "Two people change the same line [1]. Then add the file again and commit [1][2].", overlapping, lines)
    # Same excerpt, two moments; two excerpts, one moment.
    assert text == "Two people change the same line [1]. Then add the file again and commit [2]."
    assert [(c["n"], c["start_seconds"]) for c in citations] == [(1, 0.0), (2, 20.0)]


def test_citations_without_timestamps(services):
    text, citations = services.video_chat._cite_lines("Hello there. [1]", chunk_segments([], "hello there"), [])
    assert text == "Hello there. [1]" and citations[0]["start_seconds"] is None


def test_prompt_contains_the_transcript_and_the_rules(alice, chat, services):
    events(ask(alice, chat, "hello world?"))
    system = services.llm.prompts[0][0].content
    assert "[1] hello world from the video" in system and NO_ANSWER in system


def test_unanswerable_questions_get_a_clear_reply(alice, chat, services):
    services.llm.reply = NO_ANSWER
    got = events(ask(alice, chat, "Does the video mention Paris?"))
    assert [name for name, _ in got] == ["done"]
    assert got[0][1]["answer"]["content"] == NOT_FOUND_TEXT
    assert got[0][1]["answer"]["grounding"] == "not_found"


def test_unrelated_questions_never_reach_the_model(alice, chat, services):
    got = events(ask(alice, chat, "zebra?"))
    assert got[-1][1]["answer"]["grounding"] == "not_found"
    assert services.llm.prompts == []


def test_unsupported_answer_is_flagged(alice, chat, services):
    services.llm.reply = "The video was recorded in 1987 near Berlin. [1]"
    assert events(ask(alice, chat, "When was the video made?"))[-1][1]["answer"]["grounding"] == "unverified"


def test_follow_up_uses_earlier_turns(alice, chat, services):
    events(ask(alice, chat, "What does the video say about hello?"))
    events(ask(alice, chat, "Why?"))  # shares no word with the transcript
    second = services.llm.prompts[1]
    assert [m.type for m in second] == ["system", "human", "ai", "human"]
    assert second[2].content == "The video says hello world. "  # old citation numbers are gone
    assert second[-1].content.startswith("Why?\n")
    assert "hello world from the video" in second[0].content


def test_overview_questions_see_the_whole_video(alice, chat, services):
    events(ask(alice, chat, "Give me an overview"))
    assert "hello world from the video" in services.llm.prompts[0][0].content


@pytest.mark.parametrize("status,text", [(429, "request limit"), (500, "didn’t answer")])
def test_model_failure_is_reported_and_nothing_is_stored(alice, chat, services, status, text):
    services.llm.error = httpx.HTTPStatusError(
        "secret upstream detail", request=httpx.Request("POST", "https://x"), response=httpx.Response(status))
    name, data = events(ask(alice, chat, "hello?"))[-1]
    assert name == "error" and data["error"]["code"] == "llm_failed"
    assert text in data["error"]["message"] and "secret" not in str(data)
    assert alice.get(f"{chat['path']}/messages").json() == []


def test_chat_deleted_while_answering(alice, chat, services, monkeypatch):
    original = services.llm.stream

    def stream(messages):
        yield from original(messages)
        assert alice.delete(chat["path"]).status_code == 204
    monkeypatch.setattr(services.llm, "stream", stream)
    assert events(ask(alice, chat, "hello?"))[-1][1]["error"]["code"] == "not_found"


def test_too_many_answers_at_once(alice, chat, monkeypatch):
    from api.routers import chat as router
    monkeypatch.setitem(router._answering, uuid.UUID(alice.user["id"]), router.MAX_ANSWERS_PER_USER)
    assert events(ask(alice, chat, "hello?"))[0][1]["error"]["code"] == "busy"


def test_slots_are_released(alice, chat):
    from api.routers import chat as router
    for _ in range(3):
        assert events(ask(alice, chat, "hello?"))[-1][0] == "done"
    assert uuid.UUID(alice.user["id"]) not in router._answering


def test_question_validation(alice, chat):
    assert ask(alice, chat, "   ").status_code == 422
    assert ask(alice, chat, "x" * 2001).status_code == 422


# ---------------------------------------------------------------- access control

def test_bob_cannot_ask_in_alices_chat(bob, chat, services):
    r = ask(bob, chat, "hello world?")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert services.llm.prompts == []


def test_bob_cannot_point_his_chat_at_alices_transcript(alice, bob, chat, services):
    job = wait_for(bob, bob.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"])
    session = bob.post("/api/v1/chat/sessions", json={"video_id": job["video_id"]}).json()
    mine = {"path": f"/api/v1/chat/sessions/{session['id']}"}
    assert ask(bob, mine, "hello?", transcript_id=chat["transcript_id"]).status_code == 404
    assert services.llm.prompts == []


def test_transcript_must_belong_to_the_chats_video(alice, chat):
    other = wait_for(alice, alice.post("/api/v1/transcriptions", json={"url": "https://youtu.be/jNQXAC9IVRw"}).json()["job_id"])
    assert ask(alice, chat, "hello?", transcript_id=other["transcript_id"]).status_code == 404


def test_asking_requires_login(client, chat):
    assert client.post(f"{chat['path']}/ask", json={"question": "hello?"}).status_code == 401


def test_deleting_a_video_removes_its_vectors(alice, chat, services):
    index, user = services.video_chat.index, alice.user["id"]
    assert index.search(user, chat["transcript_id"], "hello", 5)  # indexed by the job itself
    assert alice.delete(f"/api/v1/library/videos/{chat['video_id']}").status_code == 204
    assert index.search(user, chat["transcript_id"], "hello", 5) == []


def test_processing_succeeds_when_indexing_fails(alice, services, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("vector store offline")
    monkeypatch.setattr(services.video_chat, "index_transcript", broken)
    job = wait_for(alice, alice.post("/api/v1/transcriptions", json={"url": URL}).json()["job_id"])
    assert job["status"] == "succeeded"

"""Chat about a video: sessions, stored messages and streamed answers.

Everything is scoped to the user and one of their videos. ``/ask`` answers from
the video's transcript (see ``core.chat_with_video``).
"""

from __future__ import annotations

import json
import threading
import uuid
from collections import Counter
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import repository
from api.dependencies import CurrentUser, get_ai_services, get_current_user, get_db
from api.errors import ConflictError, ResourceNotFoundError, describe_error, error_body
from api.schemas import (
    ChatAsk,
    ChatMessageCreate,
    ChatMessageOut,
    ChatSessionCreate,
    ChatSessionOut,
    ErrorResponse,
    Page,
)
from api.services import AIServices
from core.chat_with_video import HISTORY_MESSAGES, Answer, Turn
from core.exceptions import VideoAssistantError
from core.logging_config import get_logger
from core.transcriber import Segment
from db.base import utcnow
from db.models import ChatMessage, ChatRole, ChatSession
from db.session import session_scope

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])

_R = {401: {"model": ErrorResponse, "description": "Not authenticated"},
      404: {"model": ErrorResponse, "description": "Not found (or not yours)"}}


@router.post("/sessions", response_model=ChatSessionOut, status_code=status.HTTP_201_CREATED, responses=_R,
             summary="Start a chat about one of your videos")
def create_session(body: ChatSessionCreate, current: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    video = repository.get_video(db, current.id, body.video_id)  # 404 if not yours
    session = ChatSession(user_id=current.id, video_id=video.id, title=body.title or video.title)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/sessions", response_model=Page[ChatSessionOut], responses=_R, summary="List your chat sessions")
def list_sessions(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                  current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items, total = repository.list_owned(db, ChatSession, current.id, limit, offset, ChatSession.updated_at)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/sessions/{session_id}", response_model=ChatSessionOut, responses=_R, summary="Get a chat session")
def get_session(session_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return repository.get_chat_session(db, current.id, session_id)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_R,
               summary="Delete a chat session and its messages")
def delete_session(session_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(repository.get_chat_session(db, current.id, session_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut], responses=_R,
            summary="List messages in a session (oldest first)")
def list_messages(session_id: str, limit: int = Query(100, ge=1, le=500),
                  current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    session = repository.get_chat_session(db, current.id, session_id)
    return db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at).limit(limit)
    ).all()


@router.post("/sessions/{session_id}/messages", response_model=ChatMessageOut, status_code=status.HTTP_201_CREATED,
             responses=_R, summary="Add a note to a session without asking for an answer")
def add_message(session_id: str, body: ChatMessageCreate,
                current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    session = repository.get_chat_session(db, current.id, session_id)
    message = ChatMessage(session_id=session.id, role=ChatRole.user, content=body.content)
    session.updated_at = utcnow()
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


# ---------------------------------------------------------------- answers

MAX_ANSWERS_PER_USER = 2
_answering: Counter[uuid.UUID] = Counter()
_answering_lock = threading.Lock()


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _history(db: Session, session_id: uuid.UUID, transcript_id: uuid.UUID) -> list[Turn]:
    rows = db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc()).limit(HISTORY_MESSAGES)
    ).all()
    return [
        Turn(m.role.value, m.content,
             tuple(c["chunk"] for c in m.citations or []) if m.transcript_id == transcript_id else ())
        for m in reversed(rows) if m.role != ChatRole.system
    ]


@router.post(
    "/sessions/{session_id}/ask",
    response_class=StreamingResponse,
    responses={**_R, 200: {"content": {"text/event-stream": {}}, "description": "Server-sent events"},
               409: {"model": ErrorResponse, "description": "The video has no transcript"}},
    summary="Ask about the video and stream the answer",
    description="Events: `token` (`{text}`) while the answer is written, then `done` (`{question, answer}`, the "
                "stored messages) or `error` (`{error}`). The text in `done` is final and replaces the tokens. "
                "The question and answer are stored together, only when the answer is complete.",
)
def ask(session_id: str, body: ChatAsk, request: Request,
        current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db),
        services: AIServices = Depends(get_ai_services)):
    # Ownership is checked here, before any search: session, then its video, then the transcript.
    session = repository.get_chat_session(db, current.id, session_id)
    if body.transcript_id:
        transcript = repository.get_transcript(db, current.id, body.transcript_id)
        if transcript.video_id != session.video_id:
            raise ResourceNotFoundError("Transcript not found.")
    else:
        transcripts = repository.get_video(db, current.id, session.video_id).transcripts
        if not transcripts:
            raise ConflictError("This video has no transcript to answer from.")
        transcript = transcripts[-1]

    user_id, chat_id, asked_at = current.id, session.id, utcnow()
    transcript_id, video_id, text = transcript.id, transcript.video_id, transcript.text
    segments = [Segment(s.start_seconds, s.end_seconds, s.text) for s in transcript.segments]
    history = _history(db, chat_id, transcript_id)
    db.close()  # don't hold a connection while the model writes
    factory = request.app.state.session_factory

    def store(answer: Answer) -> dict:
        with session_scope(factory) as tx:
            # Scoped again: the chat may have been deleted while the answer was written.
            chat = repository.get_chat_session(tx, user_id, chat_id)
            question = ChatMessage(session_id=chat.id, role=ChatRole.user, content=body.question, created_at=asked_at)
            reply = ChatMessage(session_id=chat.id, role=ChatRole.assistant, content=answer.content, created_at=utcnow(),
                                transcript_id=transcript_id, citations=answer.citations, grounding=answer.grounding)
            tx.add_all([question, reply])
            chat.updated_at = utcnow()
            tx.flush()
            return {"question": ChatMessageOut.model_validate(question).model_dump(mode="json"),
                    "answer": ChatMessageOut.model_validate(reply).model_dump(mode="json")}

    def events() -> Iterator[str]:
        with _answering_lock:
            busy = _answering[user_id] >= MAX_ANSWERS_PER_USER
            if not busy:
                _answering[user_id] += 1
        if busy:
            yield _event("error", error_body("busy", "Wait for your other answers to finish."))
            return
        try:
            for part in services.video_chat.stream(user_id, transcript_id, video_id, segments, text,
                                                   body.question, history):
                yield _event("done", store(part)) if isinstance(part, Answer) else _event("token", {"text": part})
        except VideoAssistantError as exc:
            yield _event("error", error_body(describe_error(exc)[0], exc.user_message))
        except Exception:
            logger.exception("Answering in chat %s failed", chat_id)
            yield _event("error", error_body("internal_error", "Something went wrong while answering. Try again."))
        finally:  # also runs when the reader disconnects
            with _answering_lock:
                _answering[user_id] -= 1
                if _answering[user_id] <= 0:
                    del _answering[user_id]

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})

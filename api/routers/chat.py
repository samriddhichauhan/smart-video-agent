"""Chat sessions and messages, scoped to the user and one of their videos.

This phase stores conversations. Generating assistant replies (RAG over the
transcript) is planned for a later phase; until then only user messages can be
posted through the API.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import repository
from api.dependencies import CurrentUser, get_current_user, get_db
from api.schemas import (
    ChatMessageCreate,
    ChatMessageOut,
    ChatSessionCreate,
    ChatSessionOut,
    ErrorResponse,
    Page,
)
from db.base import utcnow
from db.models import ChatMessage, ChatRole, ChatSession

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
             responses=_R, summary="Add a message to a session")
def add_message(session_id: str, body: ChatMessageCreate,
                current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    session = repository.get_chat_session(db, current.id, session_id)
    message = ChatMessage(session_id=session.id, role=ChatRole.user, content=body.content)
    session.updated_at = utcnow()
    db.add(message)
    db.commit()
    db.refresh(message)
    return message

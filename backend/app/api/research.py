from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.db.models import Conversation, User
from app.db.session import get_db
from app.llm import LLMError
from app.research.service import ask
from app.schemas import AskIn, ConversationDetail, ConversationOut, ConversationSummary, MessageOut

logger = logging.getLogger("aerosage.research")
router = APIRouter(prefix="/api/conversations", tags=["research"])


def _own(db: Session, user: User, conversation_id: uuid.UUID) -> Conversation:
    conv = db.scalar(select(Conversation).options(selectinload(Conversation.messages))
                     .where(Conversation.id == conversation_id))
    if not conv or conv.owner_id != user.id:
        raise AppError(404, "not_found", "Conversation not found.")
    return conv


@router.post("", response_model=ConversationOut, status_code=201)
def create(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Conversation:
    conv = Conversation(owner_id=user.id)
    db.add(conv)
    db.commit()
    return conv


@router.get("", response_model=list[ConversationSummary])
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[ConversationSummary]:
    stmt = (select(Conversation).options(selectinload(Conversation.messages))
            .where(Conversation.owner_id == user.id).order_by(Conversation.updated_at.desc()).limit(200))
    out = []
    for conv in db.scalars(stmt):
        cited = {c["document_title"]: None for m in conv.messages if m.role == "assistant"
                 for st in (m.payload or {}).get("statements", []) for c in st.get("citations", [])}
        out.append(ConversationSummary(
            id=conv.id, title=conv.title, created_at=conv.created_at, updated_at=conv.updated_at,
            question_count=sum(m.role == "user" for m in conv.messages), cited_documents=list(cited),
        ))
    return out


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _own(db, user, conversation_id)


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    db.delete(_own(db, user, conversation_id))
    db.commit()


@router.post("/{conversation_id}/messages", response_model=MessageOut)
def post_message(conversation_id: uuid.UUID, body: AskIn, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    limiter.check(f"ask:{user.id}", get_settings().asks_per_minute)
    conv = _own(db, user, conversation_id)
    try:
        return ask(db, conv, body.content.strip(), body.document_ids, body.categories)
    except LLMError as e:
        db.rollback()
        logger.warning("llm unavailable: %s", e)
        raise AppError(503, "llm_unavailable", "The language model is unavailable or out of quota, including any backup. "
                       "Try again later or check the LLM settings.") from e

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.db.models import Chunk, Document, DocumentVersion, User
from app.db.session import get_db

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("/live")
def live() -> dict:
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> dict:
    """Public readiness probe. Reveals nothing about stored data."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


@router.get("/ingestion")
def ingestion(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Processing counts for the signed-in user's own documents."""
    stmt = (select(DocumentVersion.status, func.count()).join(Document, Document.id == DocumentVersion.document_id)
            .where(Document.owner_id == user.id).group_by(DocumentVersion.status))
    backlog = db.scalar(select(func.count(Chunk.id)).join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
                        .join(Document, Document.id == DocumentVersion.document_id)
                        .where(Document.owner_id == user.id, Chunk.embedding.is_(None)))
    # embedding_backlog: passages searchable through the backup model only, waiting for primary vectors
    return {"ingestion": {k.value: v for k, v in db.execute(stmt).all()}, "embedding_backlog": backlog or 0}

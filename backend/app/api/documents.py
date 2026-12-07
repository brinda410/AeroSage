from __future__ import annotations

import re
import threading
import unicodedata
import uuid
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.db.models import Document, DocumentVersion, Page, SourceCategory, User, VersionStatus
from app.db.session import get_db
from app.ingestion import storage
from app.ingestion.pipeline import register_upload
from app.retrieval.search import CHANNELS, RRF_K, search
from app.schemas import DocumentOut, DocumentPatch, PageOut, SearchOut, VersionOut

router = APIRouter(prefix="/api/documents", tags=["documents"])
_UNSAFE_NAME = re.compile(r"[^\w .()\-]")
_PDF_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream", ""}


def safe_filename(name: str | None) -> str:
    """Display-only name: no path parts, control characters or markup; the file is stored by its hash."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = unicodedata.normalize("NFKC", base)
    base = _UNSAFE_NAME.sub("_", base).strip(" .")[:200]
    return base if base.lower().endswith(".pdf") else (base or "document") + ".pdf"


def clean_text(value: str | None) -> str | None:
    """Drops control characters from free-text form fields."""
    if value is None:
        return None
    cleaned = "".join(ch for ch in value if unicodedata.category(ch)[0] != "C" or ch in "\t").strip()
    return cleaned or None


def _own_document(db: Session, user: User, document_id: uuid.UUID) -> Document:
    doc = db.scalar(select(Document).options(selectinload(Document.versions)).where(Document.id == document_id))
    if not doc or doc.owner_id != user.id:  # same response for missing and foreign: no existence leak
        raise AppError(404, "not_found", "Document not found.")
    return doc


def _own_version(doc: Document, version_id: uuid.UUID | None) -> DocumentVersion:
    if version_id is None:
        ready = [v for v in doc.versions if v.status == VersionStatus.ready]
        if not (ready or doc.versions):
            raise AppError(404, "not_found", "Document has no versions.")
        return (ready or doc.versions)[-1]
    for v in doc.versions:
        if v.id == version_id:
            return v
    raise AppError(404, "not_found", "Version not found.")


_UPLOAD_SLOT = threading.Lock()


@router.post("", response_model=VersionOut, status_code=202)
async def upload(
    file: UploadFile = File(...),
    category: SourceCategory | None = Form(None),
    title: str | None = Form(None, max_length=500),
    document_id: uuid.UUID | None = Form(None),
    source_url: str | None = Form(None, max_length=1000),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> DocumentVersion:
    limiter.check(f"upload:{user.id}", get_settings().uploads_per_minute)
    if (file.content_type or "").split(";")[0].strip().lower() not in _PDF_TYPES:
        raise AppError(415, "not_a_pdf", "Only PDF files are accepted.")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(413, "file_too_large", f"Files are limited to {get_settings().max_upload_mb} MB.")
    source_url = clean_text(source_url)
    if source_url:
        parts = urlsplit(source_url)
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.username or parts.password:
            raise AppError(422, "invalid_source_url", "Source URL must be a plain http(s) address.")
    # Validation, hashing and storing a large PDF is slow CPU and I/O work. Run it off the event loop so health
    # checks and other requests keep being answered, and one upload at a time so memory stays bounded.
    def _register() -> DocumentVersion:
        with _UPLOAD_SLOT:
            return register_upload(db, user.id, data, safe_filename(file.filename), category, clean_text(title),
                                   document_id, source_url)

    return await run_in_threadpool(_register)


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[Document]:
    stmt = (select(Document).options(selectinload(Document.versions))
            .where(Document.owner_id == user.id).order_by(Document.created_at.desc()))
    return list(db.scalars(stmt))


@router.get("/search", response_model=SearchOut)
def search_documents(
    q: str = Query(min_length=2, max_length=500),
    document_id: list[uuid.UUID] | None = Query(None),
    category: list[SourceCategory] | None = Query(None),
    k: int = Query(10, ge=1, le=50),
    channel: list[Literal["fulltext", "vector", "vector_local", "identifier"]] | None = Query(None),
    candidates: int = Query(40, ge=5, le=200),
    rrf_k: int = Query(RRF_K, ge=1, le=500),
    identifier_weight: float = Query(1.0, ge=0, le=10),
    rerank: bool = True,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> SearchOut:
    r = search(db, user.id, q, k=k, document_ids=document_id, categories=category,
               channels=tuple(channel) if channel else CHANNELS, candidates=candidates, rrf_k=rrf_k,
               weights={"identifier": identifier_weight}, rerank=rerank)
    return SearchOut(query_identifiers=r.query_identifiers, channels=r.channels, timings_ms=r.timings_ms,
                     passages=[p.__dict__ for p in r.passages])


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _own_document(db, user, document_id)


@router.patch("/{document_id}", response_model=DocumentOut)
def patch_document(document_id: uuid.UUID, body: DocumentPatch, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    doc = _own_document(db, user, document_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field in ("title", "identifier"):
            value = clean_text(value)
            if field == "title" and not value:
                raise AppError(422, "invalid_title", "Title cannot be empty.")
        setattr(doc, field, value)
    db.commit()
    return doc


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own_document(db, user, document_id))
    db.commit()


@router.post("/{document_id}/versions/{version_id}/retry", response_model=VersionOut)
def retry_version(document_id: uuid.UUID, version_id: uuid.UUID, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    v = _own_version(_own_document(db, user, document_id), version_id)
    if v.status != VersionStatus.failed and not v.stalled:
        raise AppError(409, "not_retryable", "Only failed or stalled versions can be retried.")
    v.status, v.attempts, v.error, v.locked_at = VersionStatus.queued, 0, None, None
    db.commit()
    return v


@router.get("/{document_id}/pages", response_model=list[PageOut])
def get_pages(document_id: uuid.UUID, version_id: uuid.UUID | None = None, start: int = Query(1, ge=1),
              limit: int = Query(20, ge=1, le=100), user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    v = _own_version(_own_document(db, user, document_id), version_id)
    stmt = (select(Page).where(Page.version_id == v.id, Page.page_number >= start)
            .order_by(Page.page_number).limit(limit))
    return [PageOut(page_number=p.page_number, text=p.text) for p in db.scalars(stmt)]


@router.get("/{document_id}/file")
def get_file(document_id: uuid.UUID, version_id: uuid.UUID | None = None, user: User = Depends(current_user),
             db: Session = Depends(get_db)) -> Response:
    v = _own_version(_own_document(db, user, document_id), version_id)
    try:
        data = bytes(storage.read(v.storage_key))
    except FileNotFoundError as e:
        raise AppError(404, "file_missing", "The original file is no longer stored.") from e
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{v.sha256[:12]}.pdf"',
                             "X-Content-Type-Options": "nosniff",
                             # the PDF may be opened directly: no scripts, no same-origin access
                             "Content-Security-Policy": "sandbox; default-src 'none'; object-src 'self'"})

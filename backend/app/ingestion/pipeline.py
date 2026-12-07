from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import log
from app.db.models import Chunk, Document, DocumentVersion, Page, SourceCategory, VersionStatus
from app.ingestion import storage
from app.ingestion.chunking import chunk_pages
from app.ingestion.extract import classify, derive_title, document_metadata, extract_pages, primary_identifier
from app.ingestion.validate import validate_pdf
from app.retrieval.embeddings import EmbeddingQuotaError, EmbeddingRateLimitError, get_backup_embedder, get_embedder
from app.retrieval.text import extract_identifiers

try:
    from openai import APIError as _OpenAIError
except ImportError:  # the openai extra is optional
    _OpenAIError = EmbeddingQuotaError
_PROVIDER_ERRORS = (EmbeddingQuotaError, EmbeddingRateLimitError, _OpenAIError)

logger = logging.getLogger("aerosage.ingestion")


def register_upload(
    db: Session,
    owner_id: uuid.UUID,
    data: bytes,
    filename: str,
    category: SourceCategory | None = None,
    title: str | None = None,
    document_id: uuid.UUID | None = None,
    source_url: str | None = None,
) -> DocumentVersion:
    page_count = validate_pdf(data)
    sha = hashlib.sha256(data).hexdigest()

    dup = db.scalar(select(DocumentVersion).where(DocumentVersion.owner_id == owner_id, DocumentVersion.sha256 == sha))
    if dup:
        title = dup.document.title if dup.document else str(dup.document_id)
        raise AppError(409, "duplicate", f"This file is already in your repository as \"{title}\" ({dup.status.value}). "
                       "Retry or delete it there instead of uploading it again.")

    if document_id:
        doc = db.get(Document, document_id)
        if not doc or doc.owner_id != owner_id:
            raise AppError(404, "not_found", "Document not found.")
    else:
        doc = Document(owner_id=owner_id, title=(title or filename)[:500], category=category or SourceCategory.other)
        db.add(doc)
        db.flush()

    next_version = (db.scalar(select(func.max(DocumentVersion.version_number)).where(
        DocumentVersion.document_id == doc.id)) or 0) + 1
    storage.save(sha, data)
    version = DocumentVersion(
        document_id=doc.id, owner_id=owner_id, version_number=next_version, sha256=sha,
        filename=filename[:300], size_bytes=len(data), storage_key=sha, source_url=source_url,
        page_count=page_count, status=VersionStatus.queued,
        extracted_metadata={"user_category": category.value if category else None, "user_title": title},
    )
    db.add(version)
    db.commit()
    log(logger, "upload registered", version_id=str(version.id), document_id=str(doc.id), pages=page_count)
    return version


def process_version(db: Session, version: DocumentVersion) -> None:
    s = get_settings()
    t0 = datetime.now(UTC)
    data = storage.read(version.storage_key)
    pages = extract_pages(data)
    del data  # the original can be tens of MB; only the text is needed from here on
    if not any(p.strip() for p in pages):
        raise ValueError("no extractable text (scanned PDF?); OCR is not supported yet")

    db.execute(delete(Chunk).where(Chunk.version_id == version.id))
    db.execute(delete(Page).where(Page.version_id == version.id))
    db.add_all(Page(version_id=version.id, page_number=n, text=t) for n, t in enumerate(pages, 1))

    spans = chunk_pages(pages, s.chunk_words, s.chunk_overlap_words)
    texts = [pages[sp.page_number - 1][sp.start:sp.end] for sp in spans]
    embed_inputs = [f"{sp.heading}\n{t}" if sp.heading else t for sp, t in zip(spans, texts, strict=True)]
    global _primary_paused_until, _backup_paused_until
    backup = get_backup_embedder()
    local_vectors: list = [None] * len(embed_inputs)
    if backup and time.monotonic() >= _backup_paused_until:
        try:
            local_vectors = backup.embed_documents(embed_inputs)
        except Exception as e:  # a hosted backup can refuse too; the idle worker fills these in later
            _backup_paused_until = time.monotonic() + _pause_for(e)
            log(logger, "backup embeddings deferred", logging.WARNING, version_id=str(version.id),
                error=f"{type(e).__name__}: {str(e)[:200]}")
    embedder = get_embedder()
    batch = getattr(embedder, "batch_size", None)
    if time.monotonic() < _primary_paused_until or (batch and len(embed_inputs) > batch):
        # The provider refused recently, or the document needs several rate-limited requests. Don't make the
        # upload wait: store it now (searchable by full text and identifier) and let the idle worker add the
        # vectors afterwards.
        vectors, primary_status = [None] * len(embed_inputs), "pending"
    else:
        try:
            vectors = embedder.embed_documents(embed_inputs)
            primary_status = "complete"
        except Exception as e:
            if backup is None and not isinstance(e, _PROVIDER_ERRORS):
                raise
            # The embedding service refused (quota, rate limit, bad key, outage): store the document anyway.
            _primary_paused_until = time.monotonic() + _pause_for(e)
            log(logger, "primary embeddings deferred", logging.WARNING, version_id=str(version.id),
                error=f"{type(e).__name__}: {str(e)[:200]}")
            vectors, primary_status = [None] * len(embed_inputs), "pending"
    db.add_all(
        Chunk(version_id=version.id, page_number=sp.page_number, start_char=sp.start, end_char=sp.end,
              heading=sp.heading, text=t, identifiers=extract_identifiers(t), embedding=v, embedding_local=lv)
        for sp, t, v, lv in zip(spans, texts, vectors, local_vectors, strict=True)
    )

    meta = document_metadata(pages)
    detected, scores = classify(pages)
    doc = version.document
    user_meta = version.extracted_metadata or {}
    if not user_meta.get("user_category"):
        doc.category = detected
    if not user_meta.get("user_title") and version.version_number == 1:
        doc.title = derive_title(pages, version.filename)
    doc.identifier = doc.identifier or primary_identifier(doc.category, meta)
    version.extracted_metadata = {
        **user_meta, **meta, "detected_category": detected.value, "classification_scores": scores,
        "chunk_count": len(spans), "embedding_provider": get_embedder().name,
        "backup_embedding": backup.name if backup else None, "primary_embeddings": primary_status,
    }
    version.page_count = len(pages)
    version.status = VersionStatus.ready
    version.error = None
    version.processed_at = datetime.now(UTC)
    db.commit()
    log(logger, "version processed", version_id=str(version.id), pages=len(pages), chunks=len(spans),
        ms=round((datetime.now(UTC) - t0).total_seconds() * 1000))


_primary_paused_until = 0.0
_backup_paused_until = 0.0
BACKFILL_PAUSE_SECONDS = 15 * 60
RATE_LIMIT_PAUSE_SECONDS = 2 * 60


def _pause_for(err: Exception) -> float:
    """A per-minute limit clears quickly; a daily quota, a bad key or an outage does not."""
    return RATE_LIMIT_PAUSE_SECONDS if isinstance(err, EmbeddingRateLimitError) else BACKFILL_PAUSE_SECONDS


def _inputs(rows) -> list[str]:
    return [f"{r.heading}\n{r.text}" if r.heading else r.text for r in rows]


def backfill_embeddings(db: Session) -> bool:
    """Fills in vectors that are missing: backup vectors for chunks made before the backup existed, and
    primary vectors for chunks processed while the primary provider was out of quota. Returns True if it
    did any work. After a primary failure it waits 15 minutes before trying the primary again."""
    global _primary_paused_until, _backup_paused_until
    did_work = False
    if get_settings().backup_embedding != "none" and time.monotonic() >= _backup_paused_until:
        # One provider request per commit, so a refusal halfway never throws away vectors already paid for.
        size = getattr(get_backup_embedder(), "batch_size", 256)
        rows = db.execute(select(Chunk.id, Chunk.heading, Chunk.text).where(Chunk.embedding_local.is_(None))
                          .order_by(Chunk.id).limit(size)).all()
        if rows:
            try:
                vecs = get_backup_embedder().embed_documents(_inputs(rows))  # type: ignore[union-attr]
            except Exception as e:  # e.g. model files missing; don't retry every poll
                _backup_paused_until = time.monotonic() + _pause_for(e)
                log(logger, "backup embedding backfill paused", logging.WARNING, error=f"{type(e).__name__}: {str(e)[:200]}")
                return did_work
            db.execute(update(Chunk), [{"id": r.id, "embedding_local": v} for r, v in zip(rows, vecs, strict=True)])
            db.commit()
            did_work = True
    if time.monotonic() >= _primary_paused_until:
        rows = db.execute(select(Chunk.id, Chunk.heading, Chunk.text).where(Chunk.embedding.is_(None))
                          .order_by(Chunk.id).limit(get_settings().embedding_batch_size)).all()
        if rows:
            try:
                vecs = get_embedder().embed_documents(_inputs(rows))
            except Exception as e:
                _primary_paused_until = time.monotonic() + _pause_for(e)
                log(logger, "primary embedding backfill paused", logging.WARNING, error=f"{type(e).__name__}: {str(e)[:200]}")
                return did_work
            db.execute(update(Chunk), [{"id": r.id, "embedding": v} for r, v in zip(rows, vecs, strict=True)])
            db.commit()
            did_work = True
    return did_work

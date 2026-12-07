"""Hybrid search: full text, vector and identifier channels fused with RRF."""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from functools import lru_cache

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Chunk, Document, DocumentVersion, SourceCategory, VersionStatus
from app.retrieval.embeddings import get_backup_embedder, get_embedder
from app.retrieval.text import expand_abbreviations, extract_identifiers

RRF_K = 60
logger = logging.getLogger("aerosage.retrieval")
CHANNELS = ("fulltext", "vector", "vector_local", "identifier")
_TERM = re.compile(r"[a-z0-9]{2,}")


@dataclass
class Passage:
    chunk_id: int
    document_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    document_title: str
    document_identifier: str | None
    category: str
    page_number: int
    start_char: int
    end_char: int
    heading: str | None
    text: str
    score: float
    ranks: dict[str, int | None] = field(default_factory=dict)


@dataclass
class SearchResult:
    passages: list[Passage]
    query_identifiers: list[str]
    timings_ms: dict[str, float]
    channels: list[str]


def _latest_ready_versions(owner_id: uuid.UUID):
    latest = (
        select(DocumentVersion.document_id, func.max(DocumentVersion.version_number).label("vn"))
        .where(DocumentVersion.owner_id == owner_id, DocumentVersion.status == VersionStatus.ready)
        .group_by(DocumentVersion.document_id)
        .subquery()
    )
    return (
        select(DocumentVersion.id)
        .join(latest, and_(DocumentVersion.document_id == latest.c.document_id,
                           DocumentVersion.version_number == latest.c.vn))
    )


def _scoped(stmt: Select, owner_id: uuid.UUID, document_ids: list[uuid.UUID] | None,
            categories: list[SourceCategory] | None) -> Select:
    stmt = stmt.where(Chunk.version_id.in_(_latest_ready_versions(owner_id)))
    if document_ids or categories:
        stmt = stmt.join(DocumentVersion, DocumentVersion.id == Chunk.version_id).join(
            Document, Document.id == DocumentVersion.document_id)
        if document_ids:
            stmt = stmt.where(Document.id.in_(document_ids))
        if categories:
            stmt = stmt.where(Document.category.in_(categories))
    return stmt


def _rrf(rankings: dict[str, list[int]], k: int = RRF_K, weights: dict[str, float] | None = None) -> list[tuple[int, float]]:
    scores: dict[int, float] = {}
    for name, ranking in rankings.items():
        w = (weights or {}).get(name, 1.0)
        for r, cid in enumerate(ranking):
            scores[cid] = scores.get(cid, 0.0) + w / (k + r + 1)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


@lru_cache(maxsize=1)
def _reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(get_settings().rerank_model, device="cpu")


VECTOR_RETRY_SECONDS = 120
_vector_down_until = 0.0
RERANK_RETRY_SECONDS = 60
_rerank_down_until = 0.0
COHERE_RERANK_URL = "https://api.cohere.com/v2/rerank"
_rerank_window = None
_rerank_lock = threading.Lock()


def _cohere_rerank(query: str, texts: list[str]) -> list[float]:
    """Relevance score per text, from Cohere's hosted reranker."""
    import httpx

    global _rerank_window
    s = get_settings()
    if s.rerank_calls_per_minute:
        if _rerank_window is None:
            from app.retrieval.embeddings import MinuteWindow
            _rerank_window = MinuteWindow(s.rerank_calls_per_minute)
        with _rerank_lock:
            time.sleep(_rerank_window.wait_for(1))
    resp = httpx.post(COHERE_RERANK_URL, timeout=10, headers={"Authorization": f"Bearer {s.rerank_api_key}"},
                      json={"model": s.rerank_model, "query": query, "documents": [t[:4000] for t in texts]})
    resp.raise_for_status()
    scores = [0.0] * len(texts)
    for r in resp.json()["results"]:
        scores[r["index"]] = float(r["relevance_score"])
    return scores


def search(
    db: Session,
    owner_id: uuid.UUID,
    query: str,
    k: int = 10,
    candidates: int = 40,
    document_ids: list[uuid.UUID] | None = None,
    categories: list[SourceCategory] | None = None,
    channels: tuple[str, ...] = CHANNELS,
    rrf_k: int = RRF_K,
    weights: dict[str, float] | None = None,
    rerank: bool = True,
) -> SearchResult:
    timings: dict[str, float] = {}
    rankings: dict[str, list[int]] = {}
    idents = extract_identifiers(query)

    if "fulltext" in channels:
        t = time.perf_counter()
        tsq = func.websearch_to_tsquery("english", expand_abbreviations(query))
        any_terms = " | ".join(dict.fromkeys(_TERM.findall(expand_abbreviations(query).lower()))) or "''"
        tsq_any = func.to_tsquery("english", any_terms)
        rank = func.ts_rank_cd(Chunk.tsv, tsq) + 0.3 * func.ts_rank_cd(Chunk.tsv, tsq_any)
        stmt = select(Chunk.id).where(Chunk.tsv.op("@@")(tsq_any)).order_by(rank.desc()).limit(candidates)
        rankings["fulltext"] = list(db.scalars(_scoped(stmt, owner_id, document_ids, categories)))
        timings["fulltext"] = (time.perf_counter() - t) * 1e3

    global _vector_down_until
    if "vector" in channels and time.monotonic() < _vector_down_until:
        timings["vector_skipped"] = 0.0  # provider failed recently; don't make every search wait on it
    elif "vector" in channels:
        t = time.perf_counter()
        try:
            qv = get_embedder().embed_query(query)
        except Exception as e:  # e.g. embedding quota used up: keep answering from keyword and identifier search
            qv = None
            _vector_down_until = time.monotonic() + VECTOR_RETRY_SECONDS
            logger.warning("vector search skipped: %s: %s", type(e).__name__, str(e)[:200])
        timings["embed"] = (time.perf_counter() - t) * 1e3
        if qv is not None:
            t = time.perf_counter()
            stmt = (select(Chunk.id).where(Chunk.embedding.is_not(None))
                    .order_by(Chunk.embedding.cosine_distance(qv)).limit(candidates))
            rankings["vector"] = list(db.scalars(_scoped(stmt, owner_id, document_ids, categories)))
            timings["vector"] = (time.perf_counter() - t) * 1e3

    if "vector_local" in channels and get_settings().backup_embedding != "none":
        # The backup model's own vector space: always available, never mixed with the primary vectors.
        t = time.perf_counter()
        try:
            lv = get_backup_embedder().embed_query(query)  # type: ignore[union-attr]
        except Exception as e:
            lv = None
            logger.warning("backup vector search skipped: %s: %s", type(e).__name__, str(e)[:200])
        if lv is not None:
            stmt = (select(Chunk.id).where(Chunk.embedding_local.is_not(None))
                    .order_by(Chunk.embedding_local.cosine_distance(lv)).limit(candidates))
            rankings["vector_local"] = list(db.scalars(_scoped(stmt, owner_id, document_ids, categories)))
            timings["vector_local"] = (time.perf_counter() - t) * 1e3

    if "identifier" in channels and idents:
        t = time.perf_counter()
        stmt = select(Chunk.id, Chunk.identifiers).where(Chunk.identifiers.overlap(idents)).limit(candidates * 5)
        hits = db.execute(_scoped(stmt, owner_id, document_ids, categories)).all()
        wanted = set(idents)
        hits.sort(key=lambda h: -len(wanted.intersection(h.identifiers)))
        rankings["identifier"] = [h.id for h in hits[:candidates]]
        timings["identifier"] = (time.perf_counter() - t) * 1e3

    fused = _rrf(rankings, rrf_k, weights)[:candidates]
    if not fused:
        return SearchResult([], idents, timings, list(rankings))

    rows = {
        c.id: (c, v, d)
        for c, v, d in db.execute(
            select(Chunk, DocumentVersion, Document)
            .join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(Chunk.id.in_([cid for cid, _ in fused]))
        ).all()
    }

    global _rerank_down_until
    st = get_settings()
    if rerank and st.rerank_model and st.rerank_provider == "cohere" and time.monotonic() >= _rerank_down_until:
        t = time.perf_counter()
        head, tail = fused[:st.rerank_candidates], fused[st.rerank_candidates:]
        texts = [f"{rows[cid][2].title}\n{rows[cid][0].heading or ''}\n{rows[cid][0].text}" for cid, _ in head]
        try:
            scores = _cohere_rerank(query, texts)
        except Exception as e:  # trial keys allow few rerank calls a minute; keep the fused order instead
            _rerank_down_until = time.monotonic() + RERANK_RETRY_SECONDS
            logger.warning("rerank skipped: %s: %s", type(e).__name__, str(e)[:200])
        else:
            # Reranked passages first, by relevance; the rest keep their fused order below them.
            fused = sorted(zip([cid for cid, _ in head], scores, strict=True), key=lambda x: -x[1]) + \
                [(cid, 0.0) for cid, _ in tail]
            timings["rerank"] = (time.perf_counter() - t) * 1e3
    elif rerank and st.rerank_model and st.rerank_provider == "local":
        t = time.perf_counter()
        pairs = [(query, rows[cid][0].text) for cid, _ in fused]
        scores = _reranker().predict(pairs)
        fused = sorted(zip([cid for cid, _ in fused], map(float, scores), strict=True), key=lambda x: -x[1])
        timings["rerank"] = (time.perf_counter() - t) * 1e3

    passages = []
    for cid, score in fused[:k]:
        c, v, d = rows[cid]
        passages.append(Passage(
            chunk_id=c.id, document_id=d.id, version_id=v.id, version_number=v.version_number,
            document_title=d.title, document_identifier=d.identifier, category=d.category.value,
            page_number=c.page_number, start_char=c.start_char, end_char=c.end_char, heading=c.heading,
            text=c.text, score=score,
            ranks={name: (r.index(cid) + 1 if cid in r else None) for name, r in rankings.items()},
        ))
    return SearchResult(passages, idents, timings, list(rankings))

"""Backup embeddings: uploads stay READY and searchable when the primary embedding provider is out of quota."""
from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.ingestion import pipeline
from app.retrieval import search as search_mod
from app.retrieval.embeddings import EmbeddingQuotaError, HashingEmbedder, is_daily_quota
from tests.pdfs import make_pdf


class BackupModel(HashingEmbedder):
    name = "bge-small-en-v1.5"


class OutOfQuota:
    name = "openai"

    def embed_documents(self, texts):
        raise EmbeddingQuotaError("gemini-embedding-001: daily quota used up")

    def embed_query(self, text):
        raise EmbeddingQuotaError("daily quota used up")


@pytest.fixture
def with_backup(monkeypatch):
    backup = BackupModel()
    monkeypatch.setattr(get_settings(), "backup_embedding", "fastembed")
    monkeypatch.setattr(pipeline, "get_backup_embedder", lambda: backup)
    monkeypatch.setattr(search_mod, "get_backup_embedder", lambda: backup)
    monkeypatch.setattr(pipeline, "_primary_paused_until", 0.0)
    monkeypatch.setattr(pipeline, "_backup_paused_until", 0.0)
    return backup


def _chunks():
    from sqlalchemy import select

    from app.db.models import Chunk
    from app.db.session import get_sessionmaker
    with get_sessionmaker()() as db:
        return db.execute(select(Chunk.embedding, Chunk.embedding_local)).all()


def _upload(client, auth, text="Trunnion fitting inspection every 500 hours."):
    r = client.post("/api/documents", headers=auth, files={"file": ("d.pdf", make_pdf([text]), "application/pdf")})
    assert r.status_code == 202, r.text


def test_upload_is_ready_and_searchable_when_primary_quota_is_out(client, auth, drain_worker, monkeypatch, with_backup):
    monkeypatch.setattr(pipeline, "get_embedder", lambda: OutOfQuota())
    monkeypatch.setattr(search_mod, "get_embedder", lambda: OutOfQuota())
    _upload(client, auth)
    drain_worker()
    doc = client.get("/api/documents", headers=auth).json()[0]
    assert doc["versions"][0]["status"] == "ready"
    assert doc["versions"][0]["extracted_metadata"]["primary_embeddings"] == "pending"
    assert all(e is None and lv is not None for e, lv in _chunks())
    r = client.get("/api/documents/search", params={"q": "trunnion inspection interval"}, headers=auth).json()
    assert "vector_local" in r["channels"] and "vector" not in r["channels"]
    assert r["passages"]
    assert client.get("/api/health/ingestion", headers=auth).json()["embedding_backlog"] == len(_chunks())


def test_worker_fills_in_primary_vectors_once_quota_returns(client, auth, drain_worker, monkeypatch, with_backup):
    from app.db.session import get_sessionmaker

    monkeypatch.setattr(pipeline, "get_embedder", lambda: OutOfQuota())
    _upload(client, auth)
    drain_worker()
    with get_sessionmaker()() as db:
        assert pipeline.backfill_embeddings(db) is False  # still out of quota: pauses instead of looping
    assert pipeline._primary_paused_until > 0

    monkeypatch.setattr(pipeline, "get_embedder", lambda: HashingEmbedder())
    monkeypatch.setattr(pipeline, "_primary_paused_until", 0.0)
    with get_sessionmaker()() as db:
        assert pipeline.backfill_embeddings(db) is True
    assert all(e is not None for e, _ in _chunks())
    assert client.get("/api/health/ingestion", headers=auth).json()["embedding_backlog"] == 0


def test_existing_documents_get_backup_vectors_automatically(client, auth, drain_worker, monkeypatch):
    from app.db.session import get_sessionmaker

    _upload(client, auth)
    drain_worker()  # processed before a backup model was configured
    assert all(lv is None for _, lv in _chunks())
    backup = BackupModel()
    monkeypatch.setattr(get_settings(), "backup_embedding", "fastembed")
    monkeypatch.setattr(pipeline, "get_backup_embedder", lambda: backup)
    monkeypatch.setattr(pipeline, "_backup_paused_until", 0.0)
    with get_sessionmaker()() as db:
        while pipeline.backfill_embeddings(db):
            pass
    assert all(lv is not None for _, lv in _chunks())


def test_without_a_backup_a_quota_failure_still_makes_the_document_searchable(client, auth, drain_worker, monkeypatch):
    monkeypatch.setattr(pipeline, "get_embedder", lambda: OutOfQuota())
    _upload(client, auth)
    drain_worker()
    v = client.get("/api/documents", headers=auth).json()[0]["versions"][0]
    assert v["status"] == "ready" and v["extracted_metadata"]["primary_embeddings"] == "pending"
    assert all(e is None for e, _ in _chunks())


def test_without_a_backup_other_embedding_errors_still_fail_the_version(client, auth, drain_worker, monkeypatch):
    class Broken(OutOfQuota):
        def embed_documents(self, texts):
            raise ValueError("bad response")

    monkeypatch.setattr(pipeline, "get_embedder", lambda: Broken())
    _upload(client, auth)
    drain_worker()
    v = client.get("/api/documents", headers=auth).json()[0]["versions"][0]
    assert v["status"] == "failed" and "bad response" in v["error"]


def test_without_a_backup_a_rejected_api_key_still_makes_the_document_searchable(client, auth, drain_worker, monkeypatch):
    import httpx
    import openai

    class BadKey(OutOfQuota):
        def embed_documents(self, texts):
            req = httpx.Request("POST", "https://example.invalid/embeddings")
            raise openai.BadRequestError("Please pass a valid API key.", response=httpx.Response(400, request=req), body=None)

    monkeypatch.setattr(pipeline, "get_embedder", lambda: BadKey())
    _upload(client, auth)
    drain_worker()
    v = client.get("/api/documents", headers=auth).json()[0]["versions"][0]
    assert v["status"] == "ready" and v["extracted_metadata"]["primary_embeddings"] == "pending"


def test_after_a_refusal_the_next_upload_skips_the_provider(client, auth, drain_worker, monkeypatch):
    calls = []

    class Counting(OutOfQuota):
        def embed_documents(self, texts):
            calls.append(len(texts))
            return super().embed_documents(texts)

    monkeypatch.setattr(pipeline, "get_embedder", lambda: Counting())
    _upload(client, auth)
    drain_worker()
    _upload(client, auth, text="Second document about landing gear wear limits.")
    drain_worker()
    assert len(calls) == 1  # the second document did not wait on a provider that just refused
    statuses = [d["versions"][0]["status"] for d in client.get("/api/documents", headers=auth).json()]
    assert statuses == ["ready", "ready"]


def test_rate_limited_embedder_never_sleeps():
    import httpx
    import openai

    from app.retrieval.embeddings import EmbeddingRateLimitError, OpenAIEmbedder

    e = OpenAIEmbedder("m", "https://example.invalid/v1", "k")
    e.max_rate_limit_waits = 1
    slept = []
    e.sleep = slept.append

    def refuse(batch):
        req = httpx.Request("POST", "https://example.invalid/v1/embeddings")
        raise openai.RateLimitError("Resource exhausted", response=httpx.Response(429, request=req), body=None)

    e._create = refuse
    with pytest.raises(EmbeddingRateLimitError):
        e.embed_documents(["a"])
    assert slept == []


def test_a_hosted_backup_that_refuses_does_not_fail_the_upload(client, auth, drain_worker, monkeypatch):
    monkeypatch.setattr(get_settings(), "backup_embedding", "openai")
    monkeypatch.setattr(pipeline, "get_backup_embedder", lambda: OutOfQuota())
    monkeypatch.setattr(pipeline, "get_embedder", lambda: OutOfQuota())
    _upload(client, auth)
    drain_worker()
    v = client.get("/api/documents", headers=auth).json()[0]["versions"][0]
    assert v["status"] == "ready"
    assert all(e is None and lv is None for e, lv in _chunks())


def test_hosted_backup_is_built_from_settings(monkeypatch):
    from app.retrieval import embeddings

    s = get_settings()
    monkeypatch.setattr(s, "backup_embedding", "openai")
    monkeypatch.setattr(s, "backup_embedding_model", "jina-embeddings-v3")
    monkeypatch.setattr(s, "backup_embedding_base_url", "https://api.jina.ai/v1")
    monkeypatch.setattr(s, "backup_embedding_api_key", "test-key")
    embeddings.get_backup_embedder.cache_clear()
    try:
        b = embeddings.get_backup_embedder()
        assert b.name == "hosted:jina-embeddings-v3" and b.max_rate_limit_waits == 1 and b._send_dimensions
        monkeypatch.setattr(s, "backup_embedding_base_url", "https://api.cohere.ai/compatibility/v1")
        embeddings.get_backup_embedder.cache_clear()
        assert embeddings.get_backup_embedder()._send_dimensions is False
    finally:
        embeddings.get_backup_embedder.cache_clear()


def test_daily_quota_errors_are_recognised():
    assert is_daily_quota(RuntimeError("Quota exceeded for metric: embed_content_free_tier_requests_per_day"))
    assert is_daily_quota(RuntimeError("EmbedContentRequestsPerDayPerProject"))
    assert not is_daily_quota(RuntimeError("Please retry in 19.76s. requests per minute"))

import math
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.db.models import EMBEDDING_DIM
from app.retrieval.embeddings import OpenAIEmbedder, fit_dimensions


def test_fit_dimensions_truncates_and_normalizes():
    vec = fit_dimensions([3.0, 4.0] + [0.0] * (EMBEDDING_DIM + 100))
    assert len(vec) == EMBEDDING_DIM
    assert math.isclose(sum(x * x for x in vec), 1.0)
    with pytest.raises(RuntimeError):
        fit_dimensions([1.0] * (EMBEDDING_DIM - 1))


def test_openai_compatible_embedder_falls_back_when_dimensions_unsupported():
    calls = []

    def create(model, input, **kwargs):
        calls.append(kwargs)
        if "dimensions" in kwargs:
            request = httpx.Request("POST", "https://example.test/embeddings")
            raise openai.BadRequestError("bad", response=httpx.Response(400, request=request), body=None)
        return SimpleNamespace(data=[SimpleNamespace(embedding=[1.0] * 768) for _ in input])

    embedder = OpenAIEmbedder("some-model", base_url="https://example.test/v1", api_key="test")
    embedder.client = SimpleNamespace(embeddings=SimpleNamespace(create=create))

    vectors = embedder.embed_documents(["a", "b"])
    embedder.embed_query("c")

    assert [len(v) for v in vectors] == [EMBEDDING_DIM, EMBEDDING_DIM]
    assert calls == [{"dimensions": EMBEDDING_DIM}, {}, {}]


def _rate_limit_error(message: str) -> openai.RateLimitError:
    request = httpx.Request("POST", "https://example.test/embeddings")
    return openai.RateLimitError(message, response=httpx.Response(429, request=request), body=None)


def test_rate_limited_batches_wait_for_the_hint_and_retry():
    calls, waits = [], []

    def create(model, input, **kwargs):
        calls.append(len(input))
        if len(calls) == 1:
            raise _rate_limit_error("Quota exceeded for metric embed_content_free_tier_requests. Please retry in 19.76s.")
        return SimpleNamespace(data=[SimpleNamespace(embedding=[1.0] * EMBEDDING_DIM) for _ in input])

    embedder = OpenAIEmbedder("m", api_key="test", batch_size=100)
    embedder.client = SimpleNamespace(embeddings=SimpleNamespace(create=create))
    embedder.sleep = waits.append

    assert len(embedder.embed_documents(["x"] * 150)) == 150
    assert calls == [100, 100, 50]
    assert waits and 20 <= waits[0] <= 21


def test_minute_window_spaces_out_inputs():
    from app.retrieval.embeddings import MinuteWindow

    now = [0.0]
    window = MinuteWindow(90, clock=lambda: now[0])
    assert window.wait_for(90) == 0
    now[0] = 10.0
    assert 50 <= window.wait_for(90) <= 51
    now[0] = 200.0
    assert window.wait_for(10) == 0


def test_throttle_caps_batch_size():
    embedder = OpenAIEmbedder("m", api_key="test", batch_size=100, inputs_per_minute=40)
    assert embedder.batch_size == 40


def test_retry_after_parsing():
    from app.retrieval.embeddings import retry_after_seconds

    assert retry_after_seconds(_rate_limit_error("Please retry in 7s")) == 8
    assert retry_after_seconds(_rate_limit_error("slow down")) == 20


# --- backup LLM ---

class _Fake:
    def __init__(self, name, errors=()):
        self.name, self.model, self.errors, self.calls = name, f"{name}-model", list(errors), 0

    def complete_json(self, system, prompt, schema):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return schema(query=f"from {self.name}")


def _schema():
    from pydantic import BaseModel

    class Q(BaseModel):
        query: str
    return Q


def test_fallback_llm_switches_on_quota_and_rests_the_primary():
    from app.llm import FallbackLLM, LLMQuotaError

    gemini = _Fake("gemini", [LLMQuotaError("429 quota exceeded")])
    groq = _Fake("groq")
    llm = FallbackLLM([gemini, groq], cooldown=300)
    assert llm.complete_json("s", "p", _schema()).query == "from groq"
    assert (llm.name, llm.model) == ("groq", "groq-model")  # recorded in the answer payload
    llm.complete_json("s", "p", _schema())
    assert gemini.calls == 1 and groq.calls == 2  # primary skipped while it rests


def test_fallback_llm_uses_primary_again_after_cooldown():
    from app.llm import FallbackLLM, LLMQuotaError

    gemini = _Fake("gemini", [LLMQuotaError("quota")])
    llm = FallbackLLM([gemini, _Fake("groq")], cooldown=0)
    llm.complete_json("s", "p", _schema())
    assert llm.complete_json("s", "p", _schema()).query == "from gemini"


def test_fallback_llm_reports_when_every_provider_fails():
    from app.llm import FallbackLLM, LLMError

    llm = FallbackLLM([_Fake("gemini", [LLMError("down")]), _Fake("groq", [LLMError("also down")])])
    with pytest.raises(LLMError, match="down.*also down"):
        llm.complete_json("s", "p", _schema())


def test_openai_client_turns_rate_limits_into_quota_errors():
    from app.llm import LLMQuotaError, OpenAIClient

    client = OpenAIClient("gemini-x", base_url="https://generativelanguage.googleapis.com/v1beta/openai/", api_key="k")
    assert client.name == "gemini"

    def parse(**kw):
        raise _rate_limit_error("Resource has been exhausted (e.g. check quota).")

    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    with pytest.raises(LLMQuotaError):
        client.complete_json("s", "p", _schema())


def test_get_llm_builds_the_chain_from_settings(monkeypatch):
    from app.core.config import get_settings
    from app.llm import FallbackLLM, get_llm

    s = get_settings()
    for k, v in {"llm_provider": "openai", "llm_model": "gemini-x", "llm_api_key": "a",
                 "llm_base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                 "llm_fallback_provider": "openai", "llm_fallback_model": "openai/gpt-oss-20b",
                 "llm_fallback_base_url": "https://api.groq.com/openai/v1", "llm_fallback_api_key": "b"}.items():
        monkeypatch.setattr(s, k, v)
    get_llm.cache_clear()
    try:
        llm = get_llm()
        assert isinstance(llm, FallbackLLM) and [c.name for c in llm.clients] == ["gemini", "groq"]
    finally:
        get_llm.cache_clear()


def test_query_embedding_fails_fast_on_quota():
    waits = []

    def create(model, input, **kwargs):
        raise _rate_limit_error("Quota exceeded. Please retry in 30s.")

    embedder = OpenAIEmbedder("m", api_key="test")
    embedder.client = SimpleNamespace(embeddings=SimpleNamespace(create=create))
    embedder.sleep = waits.append
    with pytest.raises(RuntimeError):
        embedder.embed_query("q")
    assert waits == []  # nobody is kept waiting


def test_backup_without_a_key_is_ignored(monkeypatch):
    from app.core.config import get_settings
    from app.llm import FallbackLLM, get_llm

    s = get_settings()
    for k, v in {"llm_provider": "openai", "llm_model": "gemini-x", "llm_api_key": "a", "llm_base_url": None,
                 "llm_fallback_provider": "openai", "llm_fallback_model": "m", "llm_fallback_api_key": None}.items():
        monkeypatch.setattr(s, k, v)
    get_llm.cache_clear()
    try:
        assert not isinstance(get_llm(), FallbackLLM)
    finally:
        get_llm.cache_clear()


def test_daily_quota_stops_ingestion_waits_immediately():
    from app.retrieval.embeddings import EmbeddingQuotaError

    waits = []

    def create(model, input, **kwargs):
        raise _rate_limit_error("Quota exceeded for metric: generativelanguage.googleapis.com/embed_content_free_tier_requests, "
                                "limit: 1000, quotaId: EmbedContentRequestsPerDayPerProjectPerModel-FreeTier")

    embedder = OpenAIEmbedder("m", api_key="test")
    embedder.client = SimpleNamespace(embeddings=SimpleNamespace(create=create))
    embedder.sleep = waits.append
    with pytest.raises(EmbeddingQuotaError):
        embedder.embed_documents(["x"])
    assert waits == []

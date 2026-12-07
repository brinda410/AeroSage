"""Embedding providers. `hashing` is lexical only and meant for tests and offline runs."""
from __future__ import annotations

import collections
import hashlib
import logging
import math
import re
import time
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.db.models import EMBEDDING_DIM

logger = logging.getLogger("aerosage.embeddings")
_TOK = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class HashingEmbedder:
    name = "hashing"

    def __init__(self, dim: int = EMBEDDING_DIM):
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        toks = _TOK.findall(text.lower())
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
        v = [0.0] * self.dim
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 32) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class LocalEmbedder:
    name = "local"
    _QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model, device="cpu")
        if self.model.get_sentence_embedding_dimension() != EMBEDDING_DIM:
            raise RuntimeError(f"{model} does not produce {EMBEDDING_DIM}-dim vectors")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, batch_size=32, normalize_embeddings=True).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode([self._QUERY_PREFIX + text], normalize_embeddings=True)[0].tolist()


class EmbeddingQuotaError(RuntimeError):
    """The provider's daily quota is used up; waiting minutes will not help."""


class EmbeddingRateLimitError(RuntimeError):
    """The provider kept answering 429 after the allowed waits."""


class FastEmbedder:
    """Local ONNX embedding model (FastEmbed). No API, no quota; used as the backup provider."""

    def __init__(self, model: str, cache_dir: str | None = None):
        from fastembed import TextEmbedding

        self.name = model.split("/")[-1]
        self.model = TextEmbedding(model, cache_dir=cache_dir)

    @staticmethod
    def _fit(vec) -> list[float]:
        vec = [float(x) for x in vec]
        if len(vec) != EMBEDDING_DIM:
            raise RuntimeError(f"backup embedding model gives {len(vec)} dimensions; the index needs {EMBEDDING_DIM}")
        return vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._fit(v) for v in self.model.embed(texts, batch_size=32)]

    def embed_query(self, text: str) -> list[float]:
        return self._fit(next(iter(self.model.query_embed(text))))


def is_daily_quota(err: Exception) -> bool:
    text = re.sub(r"[\s_-]", "", str(err).lower())
    return "perday" in text or "daily" in text


class OpenAIEmbedder:
    name = "openai"
    max_rate_limit_waits = 30

    def __init__(self, model: str, base_url: str | None = None, api_key: str | None = None,
                 batch_size: int = 100, inputs_per_minute: int | None = None):
        from openai import OpenAI

        self.client, self.model = OpenAI(base_url=base_url, api_key=api_key, max_retries=2), model
        self.batch_size = max(1, min(batch_size, inputs_per_minute or batch_size))
        self.throttle = MinuteWindow(inputs_per_minute) if inputs_per_minute else None
        self._send_dimensions = True
        self.sleep = time.sleep

    def _create(self, batch: list[str]):
        import openai

        if self._send_dimensions:
            try:
                return self.client.embeddings.create(model=self.model, input=batch, dimensions=EMBEDDING_DIM)
            except openai.BadRequestError:
                self._send_dimensions = False  # endpoint rejects `dimensions`; truncate instead
        return self.client.embeddings.create(model=self.model, input=batch)

    def _request(self, batch: list[str], attempts: int | None = None) -> list[list[float]]:
        import openai

        attempts = attempts or self.max_rate_limit_waits
        for attempt in range(attempts):
            if self.throttle:
                self.sleep(self.throttle.wait_for(len(batch)))
            try:
                return [d.embedding for d in self._create(batch).data]
            except openai.RateLimitError as err:
                if is_daily_quota(err):
                    raise EmbeddingQuotaError(f"{self.model}: daily quota used up") from err
                if attempt == attempts - 1:
                    break
                wait = retry_after_seconds(err)
                logger.warning("embedding rate limited, waiting %.0fs", wait)
                self.sleep(wait)
        raise EmbeddingRateLimitError("embedding provider kept rate limiting; try again later or lower "
                                      "AEROSAGE_EMBEDDING_INPUTS_PER_MINUTE")

    def _embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            out += [fit_dimensions(v) for v in self._request(texts[i:i + self.batch_size])]
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> list[float]:
        # A person is waiting: one quick attempt, no client retries or rate-limit waits. If it fails, search
        # carries on without the vector channel.
        import openai

        client = self.client.with_options(max_retries=0, timeout=8) if hasattr(self.client, "with_options") else self.client
        try:
            data = client.embeddings.create(
                model=self.model, input=[text], **({"dimensions": EMBEDDING_DIM} if self._send_dimensions else {}))
        except openai.RateLimitError as err:
            raise (EmbeddingQuotaError if is_daily_quota(err) else EmbeddingRateLimitError)(str(err)[:200]) from err
        return fit_dimensions(data.data[0].embedding)


class MinuteWindow:
    """Sliding 60-second window over the number of inputs sent."""

    def __init__(self, limit: int, clock=time.monotonic):
        self.limit, self.clock, self.sent = limit, clock, collections.deque()

    def wait_for(self, n: int) -> float:
        now = self.clock()
        while self.sent and now - self.sent[0][0] >= 60:
            self.sent.popleft()
        used = sum(k for _, k in self.sent)
        wait = 0.0
        if used + n > self.limit and self.sent:
            # wait until enough of the window has expired
            freed, need = 0, used + n - self.limit
            for ts, k in self.sent:
                freed += k
                if freed >= need:
                    wait = 60 - (now - ts) + 0.5
                    break
        self.sent.append((now + wait, n))
        return max(wait, 0.0)


def retry_after_seconds(err: Exception, default: float = 20.0) -> float:
    headers = getattr(getattr(err, "response", None), "headers", None) or {}
    if headers.get("retry-after"):
        try:
            return min(float(headers["retry-after"]) + 1, 120.0)
        except ValueError:
            pass
    m = re.search(r"retry in ([\d.]+)\s*s", str(err), re.I)
    return min(float(m.group(1)) + 1, 120.0) if m else default


def fit_dimensions(vec: list[float]) -> list[float]:
    """Truncate a Matryoshka-style embedding to the index size and re-normalize."""
    if len(vec) < EMBEDDING_DIM:
        raise RuntimeError(f"embedding has {len(vec)} dimensions, the index needs {EMBEDDING_DIM}")
    vec = vec[:EMBEDDING_DIM]
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


@lru_cache(maxsize=1)
def get_backup_embedder() -> Embedder | None:
    s = get_settings()
    if s.backup_embedding == "fastembed":
        return FastEmbedder(s.backup_embedding_model, str(s.backup_embedding_cache) if s.backup_embedding_cache else None)
    if s.backup_embedding == "openai":
        hosted = OpenAIEmbedder(s.backup_embedding_model, s.backup_embedding_base_url, s.backup_embedding_api_key,
                                batch_size=64, inputs_per_minute=s.backup_embedding_inputs_per_minute)
        hosted.name = f"hosted:{s.backup_embedding_model}"
        if "cohere" in (s.backup_embedding_base_url or ""):
            # Cohere's OpenAI-compatible endpoint has no `dimensions`; skip the refused first call (trial keys
            # count every call) and truncate the Matryoshka vector instead.
            hosted._send_dimensions = False
            hosted.batch_size = min(96, s.backup_embedding_inputs_per_minute or 96)  # Cohere's per-call maximum
        hosted.max_rate_limit_waits = 1
        hosted.client = hosted.client.with_options(max_retries=1, timeout=30)
        return hosted
    return None


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_provider == "hashing":
        return HashingEmbedder()
    if s.embedding_provider == "openai":
        embedder = OpenAIEmbedder(s.embedding_model, s.embedding_base_url, s.embedding_api_key,
                                  s.embedding_batch_size, s.embedding_inputs_per_minute)
        # Never sleep on a 429 in the worker thread: one attempt, and on refusal the document is stored without
        # vectors (searchable by keyword and identifier) and the worker adds them when the provider allows.
        embedder.max_rate_limit_waits = 1
        embedder.client = embedder.client.with_options(max_retries=0)
        return embedder
    if s.embedding_provider == "local":
        return LocalEmbedder(s.embedding_model)
    raise RuntimeError(f"unknown embedding provider {s.embedding_provider!r}")

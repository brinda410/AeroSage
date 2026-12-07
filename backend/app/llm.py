from __future__ import annotations

import json
import logging
import threading
import time
from functools import lru_cache
from typing import Protocol, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger("aerosage.llm")


class LLMError(RuntimeError):
    pass


class LLMQuotaError(LLMError):
    """Rate limit or exhausted quota: worth switching provider for a while."""


class LLMClient(Protocol):
    name: str
    model: str

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> T: ...


class OllamaClient:
    name = "ollama"

    def __init__(self, model: str | None, url: str):
        self.model, self.url = model or "llama3.1:8b", url.rstrip("/")

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> T:
        try:
            resp = requests.post(
                f"{self.url}/api/chat",
                json={
                    "model": self.model, "stream": False, "format": schema.model_json_schema(),
                    "options": {"temperature": 0},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                },
                timeout=300,
            )
        except requests.RequestException as e:
            raise LLMError(f"cannot reach Ollama at {self.url}: {e}") from e
        if resp.status_code != 200:
            raise LLMError(f"ollama {resp.status_code}: {resp.text[:300]}")
        try:
            return schema.model_validate(json.loads(resp.json()["message"]["content"]))
        except (json.JSONDecodeError, ValidationError, KeyError) as e:
            raise LLMError(f"output did not match {schema.__name__}: {e}") from e


class OpenAIClient:
    name = "openai"

    def __init__(self, model: str, base_url: str | None = None, api_key: str | None = None, max_retries: int = 4):
        from openai import OpenAI

        self.model, self._client = model, OpenAI(base_url=base_url, api_key=api_key, max_retries=max_retries)
        if base_url:
            self.name = _host_label(base_url)

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> T:
        import openai

        try:
            resp = self._client.chat.completions.parse(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                response_format=schema,
            )
        except openai.RateLimitError as e:
            raise LLMQuotaError(f"{self.name} rate limit or quota: {str(e)[:300]}") from e
        except (openai.APIError, ValidationError) as e:
            raise LLMError(f"{self.name} error: {str(e)[:300]}") from e
        msg = resp.choices[0].message
        if msg.parsed is None:
            raise LLMError(f"no parsed output (refusal={msg.refusal!r})")
        return msg.parsed


class AnthropicClient:
    name = "anthropic"

    def __init__(self, model: str):
        import anthropic

        self.model, self._client = model, anthropic.Anthropic()

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> T:
        resp = self._client.messages.parse(
            model=self.model, max_tokens=8000, system=system,
            messages=[{"role": "user", "content": prompt}], output_format=schema,
        )
        if resp.parsed_output is None:
            raise LLMError(f"no parsed output (stop_reason={resp.stop_reason})")
        return resp.parsed_output


_KNOWN_HOSTS = {"generativelanguage.googleapis.com": "gemini", "api.groq.com": "groq",
                "openrouter.ai": "openrouter", "api.cerebras.ai": "cerebras"}


def _host_label(base_url: str) -> str:
    """Shows which OpenAI-compatible service answered, e.g. "gemini" or "groq"."""
    return _KNOWN_HOSTS.get(base_url.split("://", 1)[-1].split("/", 1)[0], "openai")


class FallbackLLM:
    """Tries each client in order. A client that hits its rate limit or quota is skipped for `cooldown`
    seconds, so requests go straight to the backup instead of waiting on a provider that will refuse."""

    def __init__(self, clients: list[LLMClient], cooldown: float = 300.0):
        self.clients, self.cooldown = clients, cooldown
        self._resting_until: dict[int, float] = {}
        self._local = threading.local()

    @property
    def used(self) -> LLMClient:
        return getattr(self._local, "used", self.clients[0])

    @property
    def name(self) -> str:
        return self.used.name

    @property
    def model(self) -> str:
        return self.used.model

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> T:
        errors = []
        now = time.monotonic()
        ready = [c for i, c in enumerate(self.clients) if self._resting_until.get(i, 0) <= now]
        for client in ready or self.clients:  # if all are resting, try them anyway
            i = self.clients.index(client)
            try:
                result = client.complete_json(system, prompt, schema)
            except LLMQuotaError as e:
                self._resting_until[i] = time.monotonic() + self.cooldown
                logger.warning("llm %s quota or rate limit; using backup for %ds", client.name, int(self.cooldown))
                errors.append(str(e))
            except LLMError as e:
                logger.warning("llm %s failed: %s", client.name, str(e)[:200])
                errors.append(str(e))
            else:
                self._local.used = client
                return result
        raise LLMError("all LLM providers failed: " + " | ".join(errors))


def _client(provider: str, model: str | None, base_url: str | None, api_key: str | None, retries: int) -> LLMClient:
    s = get_settings()
    if provider == "ollama":
        return OllamaClient(model, s.ollama_url)
    if not model:
        raise LLMError(f"set a model for LLM provider {provider!r}")
    if provider == "openai":
        return OpenAIClient(model, base_url, api_key, max_retries=retries)
    if provider == "anthropic":
        return AnthropicClient(model)
    raise LLMError(f"unknown LLM provider {provider!r}")


@lru_cache(maxsize=1)
def get_llm() -> LLMClient:
    s = get_settings()
    backup_ready = bool(s.llm_fallback_provider) and (s.llm_fallback_provider != "openai" or bool(s.llm_fallback_api_key))
    if not backup_ready:
        return _client(s.llm_provider, s.llm_model, s.llm_base_url, s.llm_api_key, retries=4)
    # With a backup configured, fail over quickly instead of retrying the primary for a minute.
    primary = _client(s.llm_provider, s.llm_model, s.llm_base_url, s.llm_api_key, retries=1)
    backup = _client(s.llm_fallback_provider, s.llm_fallback_model, s.llm_fallback_base_url,
                     s.llm_fallback_api_key, retries=2)
    return FallbackLLM([primary, backup])

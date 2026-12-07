from __future__ import annotations

import json
import logging
import sys
import time
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        extra = getattr(record, "fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return redact(json.dumps(payload, default=str))


def _secret_values() -> list[str]:
    from app.core.config import get_settings

    s = get_settings()
    values = [s.jwt_secret, s.llm_api_key, s.embedding_api_key, s.llm_fallback_api_key, s.backup_embedding_api_key, s.rerank_api_key]
    password = s.database_url.split("://", 1)[-1].split("@", 1)[0].partition(":")[2]
    values.append(password)
    return [v for v in values if v and len(v) >= 6]


def redact(text: str) -> str:
    """Masks configured secrets if one ever ends up in a log line (for example inside a provider error)."""
    for value in _secret_values():
        text = text.replace(value, "[redacted]")
    return text


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True  # replaced by our request log
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # font-encoding notices, one per page, drown the log


def log(logger: logging.Logger, msg: str, level: int = logging.INFO, **fields) -> None:
    logger.log(level, msg, extra={"fields": fields})

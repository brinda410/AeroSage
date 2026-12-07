"""Original PDFs, stored by SHA-256. Disk by default; the database for hosts without a persistent disk."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from app.core.config import get_settings


def _check(key: str) -> str:
    if len(key) != 64 or not all(c in "0123456789abcdef" for c in key):
        raise ValueError("invalid storage key")
    return key


def _path(key: str) -> Path:
    return get_settings().storage_dir / key[:2] / f"{_check(key)}.pdf"


def _use_db() -> bool:
    return get_settings().storage_backend == "database"


def save(key: str, data: bytes) -> str:
    if _use_db():
        from app.db.session import get_engine

        with get_engine().begin() as conn:
            conn.execute(text("INSERT INTO stored_files (key, data) VALUES (:k, :d) ON CONFLICT (key) DO NOTHING"),
                         {"k": _check(key), "d": data})
        return key
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    return key


def read(key: str) -> bytes:
    if _use_db():
        from app.db.session import get_engine

        with get_engine().connect() as conn:
            data = conn.execute(text("SELECT data FROM stored_files WHERE key = :k"), {"k": _check(key)}).scalar()
        if data is None:
            raise FileNotFoundError(key)
        return bytes(data)
    return _path(key).read_bytes()

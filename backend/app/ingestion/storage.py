"""Original PDFs, stored by SHA-256. Disk by default; the database for hosts without a persistent disk."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from app.core.config import get_settings


def _check(key: str) -> str:
    if len(key) != 64 or not all(c in "0123456789abcdef" for c in key):
        raise ValueError("invalid storage key")
    return key


def _path(key: str) -> Path:
    return get_settings().storage_dir / key[:2] / f"{_check(key)}.pdf"


_SLICE = 4 * 1024 * 1024


@contextmanager
def _binary_cursor(commit: bool = False):
    """A psycopg cursor in binary mode. In text mode bytea travels as hex, which doubles the memory a large PDF
    needs on the way in and roughly quintuples it on the way out; on a 512 MB host that was enough to crash."""
    from app.db.session import get_engine

    raw = get_engine().raw_connection()
    try:
        with raw.driver_connection.cursor(binary=True) as cur:
            yield cur
        if commit:
            raw.commit()
    except BaseException:
        raw.rollback()
        raise
    finally:
        raw.close()


def _use_db() -> bool:
    return get_settings().storage_backend == "database"


def save(key: str, data: bytes) -> str:
    if _use_db():
        view = memoryview(data)
        with _binary_cursor(commit=True) as cur:
            cur.execute("INSERT INTO stored_files (key, data) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING",
                        (_check(key), view[:_SLICE]))
            if cur.rowcount:  # new file: append the rest a slice at a time, in the same transaction
                for start in range(_SLICE, len(view), _SLICE):
                    cur.execute("UPDATE stored_files SET data = data || %s WHERE key = %s",
                                (view[start:start + _SLICE], key))
        return key
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    return key


def read(key: str) -> bytes | bytearray:
    if _use_db():
        # Read in slices so the driver never holds a second full copy next to the one returned.
        with _binary_cursor() as cur:
            cur.execute("SELECT octet_length(data) FROM stored_files WHERE key = %s", (_check(key),))
            row = cur.fetchone()
            if row is None:
                raise FileNotFoundError(key)
            out = bytearray()
            for start in range(1, row[0] + 1, _SLICE):
                cur.execute("SELECT substring(data FROM %s FOR %s) FROM stored_files WHERE key = %s",
                            (start, _SLICE, key))
                out += cur.fetchone()[0]
        return out
    return _path(key).read_bytes()

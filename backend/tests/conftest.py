from __future__ import annotations

import os
import re
import tempfile

import pytest

os.environ.setdefault("AEROSAGE_DATABASE_URL", "postgresql+psycopg://postgres@/aerosage_test?host=/tmp/pg")
os.environ["AEROSAGE_ENV"] = "test"
os.environ["AEROSAGE_EMBEDDING_PROVIDER"] = "hashing"
os.environ["AEROSAGE_STORAGE_DIR"] = tempfile.mkdtemp(prefix="aerosage-test-")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.ratelimit import limiter  # noqa: E402
from app.db.session import get_engine, get_sessionmaker  # noqa: E402
from app.ingestion.worker import run_once  # noqa: E402
from app.main import app  # noqa: E402
from app.research import answer as answer_mod  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    command.upgrade(Config("alembic.ini"), "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    with get_engine().begin() as conn:
        conn.execute(text("TRUNCATE users, documents, document_versions, pages, chunks, conversations, messages, stored_files CASCADE"))
    limiter.reset()
    from app.retrieval import search as search_mod
    search_mod._rerank_down_until = 0.0
    search_mod._vector_down_until = 0.0  # a failed query embedding in one test must not skip vectors in the next
    from app.ingestion import pipeline as pipeline_mod
    pipeline_mod._primary_paused_until = 0.0
    pipeline_mod._backup_paused_until = 0.0
    yield


@pytest.fixture
def client():
    return TestClient(app)


def register(client, email="analyst@example.com", password="correct horse battery") -> dict:
    """Creates an account and returns Bearer headers (the script flow), leaving no session cookie behind."""
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    client.cookies.clear()
    r = client.post("/api/auth/token", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return register(client)


@pytest.fixture
def drain_worker():
    def _drain():
        with get_sessionmaker()() as db:
            while run_once(db):
                pass
    return _drain


class ExtractiveLLM:
    """Quotes the first sentence of each source. `fabricate` adds a quote that verification must reject."""

    name, model = "test", "extractive"

    def __init__(self, fabricate: bool = False):
        self.fabricate = fabricate
        self.prompts: list[str] = []

    def complete_json(self, system, prompt, schema):
        self.prompts.append(prompt)
        if schema.__name__ == "StandaloneQuery":
            return schema(query="trunnion fitting inspection interval AD 2099-01-01")
        sources = re.findall(r'<source id="(S\d+)"[^>]*>\n(.*?)\n</source>', prompt, re.S)
        statements = []
        for sid, body in sources[:2]:
            sentence = re.split(r"(?<=[.])\s", " ".join(body.split()))[0]
            statements.append({"kind": "documented", "text": sentence, "citations": [{"source_id": sid, "quote": sentence}]})
        if self.fabricate:
            statements.append({"kind": "documented", "text": "Inspection is required every 10 hours.",
                               "citations": [{"source_id": "S1", "quote": "inspect every 10 hours without exception"}]})
        return answer_mod.AnswerIn.model_validate({"insufficient_evidence": not sources, "statements": statements})

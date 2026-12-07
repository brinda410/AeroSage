"""Single-service hosting: PDFs in the database, embedded worker, the web app served by the API."""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.ingestion import storage
from app.ingestion.worker import loop
from tests.pdfs import make_pdf

KEY = "ab" * 32


def test_database_storage_round_trip(monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_backend", "database")
    storage.save(KEY, b"%PDF-1.4 test")
    storage.save(KEY, b"ignored duplicate")
    assert storage.read(KEY) == b"%PDF-1.4 test"
    try:
        storage.read("cd" * 32)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("missing key should raise")


def test_large_files_are_stored_and_read_in_slices(monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_backend", "database")
    monkeypatch.setattr(storage, "_SLICE", 7)  # many slices, last one partial
    data = bytes(range(256)) * 3 + b"tail"
    storage.save("ef" * 32, data)
    assert storage.read("ef" * 32) == data


def test_upload_and_process_with_database_storage(client, auth, monkeypatch, drain_worker):
    monkeypatch.setattr(get_settings(), "storage_backend", "database")
    client.post("/api/documents", headers=auth, files={"file": ("a.pdf", make_pdf(["Stored in Postgres."]), "application/pdf")})
    drain_worker()
    doc = client.get("/api/documents", headers=auth).json()[0]
    assert doc["versions"][0]["status"] == "ready"
    assert client.get(f"/api/documents/{doc['id']}/file", headers=auth).content.startswith(b"%PDF")


def test_embedded_worker_loop_processes_and_stops(client, auth, monkeypatch):
    monkeypatch.setattr(get_settings(), "worker_poll_seconds", 0.05)
    client.post("/api/documents", headers=auth, files={"file": ("b.pdf", make_pdf(["Worker thread page."]), "application/pdf")})
    stop = threading.Event()
    t = threading.Thread(target=loop, args=(stop,), daemon=True)
    t.start()
    for _ in range(100):
        if client.get("/api/documents", headers=auth).json()[0]["versions"][0]["status"] == "ready":
            break
        stop.wait(0.1)
    stop.set()
    t.join(timeout=5)
    assert not t.is_alive()
    assert client.get("/api/documents", headers=auth).json()[0]["versions"][0]["status"] == "ready"


def test_api_serves_web_app_with_spa_fallback(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>app</title>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / ".env").write_text("SECRET=1")
    monkeypatch.setattr(get_settings(), "static_dir", tmp_path)
    from app.main import create_app

    c = TestClient(create_app())
    page = c.get("/documents/123")
    assert page.status_code == 200 and "<title>app</title>" in page.text
    assert "script-src 'self'" in page.headers["Content-Security-Policy"]
    asset = c.get("/assets/app.js")
    assert "immutable" in asset.headers["Cache-Control"]
    assert "SECRET" not in c.get("/.env").text  # dotfiles fall back to index.html
    assert "SECRET" not in c.get("/assets/../.env").text
    assert c.get("/api/nope").status_code == 404
    assert c.get("/api/health/live").json() == {"status": "ok"}


def test_hosted_database_urls_get_the_psycopg_driver():
    assert Settings(database_url="postgres://u:p@h/db?sslmode=require").database_url.startswith("postgresql+psycopg://u:p@h/db")
    assert Settings(database_url="postgresql://u:p@h/db").database_url == "postgresql+psycopg://u:p@h/db"

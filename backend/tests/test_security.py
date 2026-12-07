"""Security controls: sessions, CSRF, access control, headers, rate limits, uploads and secrets."""
from __future__ import annotations

import logging

from app.api.documents import safe_filename
from app.core.config import Settings, get_settings
from app.core.logging import redact
from app.core.ratelimit import limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.core.session import CSRF_COOKIE, SESSION_COOKIE
from tests.conftest import register
from tests.pdfs import make_pdf

PASSWORD = "correct horse battery"


def browser_login(client, email="pilot@example.com"):
    r = client.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    return r


# --- A07 authentication / session management ---

def test_login_sets_httponly_strict_cookies_and_no_token_in_body(client):
    r = browser_login(client)
    assert "access_token" not in r.json()
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith(SESSION_COOKIE + "="))
    csrf = next(c for c in cookies if c.startswith(CSRF_COOKIE + "="))
    assert "HttpOnly" in session and "SameSite=strict" in session and "Path=/api" in session
    assert "HttpOnly" not in csrf and "SameSite=strict" in csrf
    assert client.get("/api/auth/me").json()["email"] == "pilot@example.com"
    assert client.get("/api/auth/session").json()["email"] == "pilot@example.com"
    client.cookies.clear()
    assert client.get("/api/auth/session").json() is None


def test_cookies_are_secure_outside_development(monkeypatch):
    assert Settings(env="production", jwt_secret="x" * 40).secure_cookies is True
    assert Settings(env="development").secure_cookies is False
    assert Settings(env="production", jwt_secret="x" * 40, cookie_secure=False).secure_cookies is False


def test_passwords_are_hashed_with_salt():
    a, b = hash_password(PASSWORD), hash_password(PASSWORD)
    assert a != b and a.startswith("scrypt$") and PASSWORD not in a
    assert verify_password(PASSWORD, a) and not verify_password("wrong password", a)
    assert not verify_password(PASSWORD, None)


def test_weak_passwords_rejected(client):
    for pw in ("1234567890", "aaaaaaaaaa", "pilotpilot99"):
        r = client.post("/api/auth/register", json={"email": "pilot@example.com", "password": pw})
        assert r.status_code == 422, pw


def test_logout_revokes_cookie_and_existing_tokens(client):
    browser_login(client)
    bearer = client.post("/api/auth/token", json={"email": "pilot@example.com", "password": PASSWORD}).json()["access_token"]
    csrf = client.cookies.get(CSRF_COOKIE)
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {bearer}"}).status_code == 401


def test_tampered_or_foreign_tokens_rejected(client):
    headers = register(client)
    token = headers["Authorization"].split()[1]
    forged = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    import jwt
    other = jwt.encode({"sub": "x", "exp": 9999999999}, "an-attacker-chosen-secret-of-32-bytes!", algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401


def test_login_attempts_limited_per_email(client):
    register(client)
    codes = [client.post("/api/auth/login", json={"email": "analyst@example.com", "password": "wrong password!"}).status_code
             for _ in range(get_settings().login_attempts_per_minute + 1)]
    assert codes[-1] == 429 and 401 in codes


def test_failed_login_is_logged_without_password(client, caplog):
    with caplog.at_level(logging.WARNING, logger="aerosage.security"):
        client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "not the password"})
    assert any(r.getMessage() == "login_failed" for r in caplog.records)
    assert "not the password" not in caplog.text


# --- CSRF ---

def test_cookie_requests_that_change_state_need_csrf_token(client):
    browser_login(client)
    assert client.post("/api/conversations").status_code == 403
    assert client.post("/api/conversations", headers={"X-CSRF-Token": "guess"}).status_code == 403
    ok = client.post("/api/conversations", headers={"X-CSRF-Token": client.cookies.get(CSRF_COOKIE)})
    assert ok.status_code == 201
    assert client.get("/api/conversations").status_code == 200  # reads need no token


def test_cross_site_origin_blocked(client):
    browser_login(client)
    csrf = {"X-CSRF-Token": client.cookies.get(CSRF_COOKIE)}
    r = client.post("/api/conversations", headers={**csrf, "Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "cross_site_request"
    r = client.post("/api/conversations", headers={**csrf, "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    assert client.post("/api/conversations", headers={**csrf, "Origin": "http://localhost:5173"}).status_code == 201


# --- A01 access control ---

def test_users_cannot_reach_each_others_data(client, drain_worker):
    alice = register(client, "alice@example.com")
    bob = register(client, "bob@example.com")
    up = client.post("/api/documents", headers=alice, files={"file": ("a.pdf", make_pdf(["Alice private page."]), "application/pdf")})
    drain_worker()
    doc_id = client.get("/api/documents", headers=alice).json()[0]["id"]
    conv = client.post("/api/conversations", headers=alice).json()["id"]
    for method, path in [("get", f"/api/documents/{doc_id}"), ("get", f"/api/documents/{doc_id}/pages"),
                         ("get", f"/api/documents/{doc_id}/file"), ("delete", f"/api/documents/{doc_id}"),
                         ("post", f"/api/documents/{doc_id}/versions/{up.json()['id']}/retry"),
                         ("get", f"/api/conversations/{conv}"), ("delete", f"/api/conversations/{conv}")]:
        assert getattr(client, method)(path, headers=bob).status_code == 404, path
    assert client.get("/api/documents", headers=bob).json() == []
    assert client.get("/api/documents/search", params={"q": "Alice private"}, headers=bob).json()["passages"] == []
    assert client.get("/api/health/ingestion", headers=bob).json()["ingestion"] == {}
    assert client.get("/api/health/ingestion", headers=alice).json()["ingestion"] == {"ready": 1}


def test_public_health_reveals_no_data(client):
    body = client.get("/api/health/ready").json()
    assert body == {"status": "ok", "database": "ok"}
    assert client.get("/api/health/ingestion").status_code == 401


# --- A05 misconfiguration ---

def test_security_headers_on_api_responses(client):
    h = client.get("/api/health/live").headers
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["X-Frame-Options"] == "DENY"
    assert h["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in h["Content-Security-Policy"]
    assert h["Referrer-Policy"] == "no-referrer"


def test_cors_only_allows_listed_origins(client):
    pre = {"Access-Control-Request-Method": "POST"}
    bad = client.options("/api/auth/login", headers={**pre, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers
    good = client.options("/api/auth/login", headers={**pre, "Origin": "http://localhost:5173"})
    assert good.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_production_refuses_weak_config():
    import pytest
    with pytest.raises(RuntimeError):
        Settings(env="production", jwt_secret="short").validate_for_runtime()
    with pytest.raises(RuntimeError):
        Settings(env="production", jwt_secret="x" * 40, cors_origins=["*"]).validate_for_runtime()
    assert Settings.model_fields["env"].default == "production"  # secure unless development is chosen explicitly


def test_request_id_is_sanitised(client):
    r = client.get("/api/health/live", headers={"X-Request-ID": "abc\u0000<script>123"})
    assert r.headers["X-Request-ID"] == "abcscript123"


def test_global_rate_limit(client, auth, monkeypatch):
    monkeypatch.setattr(get_settings(), "requests_per_minute", 3)
    limiter.reset()
    codes = [client.get("/api/documents", headers=auth).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert client.get("/api/health/live").status_code == 200  # probes are exempt


# --- uploads ---

def test_upload_rejects_non_pdf_and_cleans_names(client, auth):
    r = client.post("/api/documents", headers=auth, files={"file": ("x.html", b"<script>alert(1)</script>", "text/html")})
    assert r.status_code == 415
    r = client.post("/api/documents", headers=auth, files={"file": ("x.pdf", b"<html>not a pdf</html>", "application/pdf")})
    assert r.status_code == 415
    assert safe_filename("../../etc/<img src=x onerror=alert(1)>.pdf") == "_img src_x onerror_alert(1)_.pdf"
    assert "/" not in safe_filename("..\\..\\evil.pdf") and safe_filename("") == "document.pdf"


def test_upload_rejects_credentialed_or_script_source_urls(client, auth):
    for url in ("javascript:alert(1)", "https://user:pw@example.com/a.pdf", "ftp://example.com/a.pdf"):
        r = client.post("/api/documents", headers=auth, data={"source_url": url},
                        files={"file": ("a.pdf", make_pdf(["text"]), "application/pdf")})
        assert r.status_code == 422, url


def test_pdf_download_is_sandboxed(client, auth, drain_worker):
    client.post("/api/documents", headers=auth, files={"file": ("a.pdf", make_pdf(["Hello page."]), "application/pdf")})
    drain_worker()
    doc_id = client.get("/api/documents", headers=auth).json()[0]["id"]
    r = client.get(f"/api/documents/{doc_id}/file", headers=auth)
    assert r.status_code == 200 and "sandbox" in r.headers["Content-Security-Policy"]


# --- A09 logging ---

def test_secrets_are_redacted_from_logs(monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_api_key", "sk-live-abcdef123456")
    assert redact('{"msg": "provider said sk-live-abcdef123456 is invalid"}') == '{"msg": "provider said [redacted] is invalid"}'


def test_jwt_carries_issuer_audience_and_expiry():
    import jwt
    claims = jwt.decode(create_access_token("u1"), options={"verify_signature": False})
    assert {"iss", "aud", "exp", "iat", "jti", "sub", "ver"} <= claims.keys()

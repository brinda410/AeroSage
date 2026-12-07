from tests.conftest import register


def test_register_login_me(client):
    headers = register(client)
    assert client.get("/api/auth/me", headers=headers).json()["email"] == "analyst@example.com"
    r = client.post("/api/auth/login", json={"email": "ANALYST@example.com", "password": "correct horse battery"})
    assert r.status_code == 200


def test_wrong_password_and_duplicate_email(client):
    register(client)
    assert client.post("/api/auth/login", json={"email": "analyst@example.com", "password": "wrong password!"}).status_code == 401
    r = client.post("/api/auth/register", json={"email": "analyst@example.com", "password": "another password"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"


def test_short_password_rejected(client):
    r = client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"})
    assert r.status_code == 422


def test_protected_routes_require_token(client):
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_request_id_header(client):
    r = client.get("/api/health/live", headers={"X-Request-ID": "abc123"})
    assert r.headers["X-Request-ID"] == "abc123"

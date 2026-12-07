"""Browser sessions: an HttpOnly session cookie plus a readable, session-bound CSRF cookie."""
from __future__ import annotations

from fastapi import Response

from app.core.config import get_settings
from app.core.security import create_access_token, csrf_token, decode_access_token

SESSION_COOKIE = "aerosage_session"
CSRF_COOKIE = "aerosage_csrf"
CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def start_session(response: Response, user_id: str, version: int) -> None:
    s = get_settings()
    token = create_access_token(user_id, version)
    jti = decode_access_token(token)["jti"]  # type: ignore[index]
    max_age = s.jwt_ttl_minutes * 60
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=s.secure_cookies,
                        samesite="strict", path="/api")
    # Readable by the page so it can echo it in the X-CSRF-Token header; useless without the session cookie.
    response.set_cookie(CSRF_COOKIE, csrf_token(jti), max_age=max_age, httponly=False, secure=s.secure_cookies,
                        samesite="strict", path="/")


def end_session(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(SESSION_COOKIE, path="/api", secure=s.secure_cookies, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=s.secure_cookies, samesite="strict")

from __future__ import annotations

import hmac
import uuid

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import csrf_token, decode_access_token
from app.core.session import CSRF_HEADER, SESSION_COOKIE, UNSAFE_METHODS
from app.db.models import User
from app.db.session import get_db


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Accepts a Bearer token (scripts) or the session cookie (browser). Cookie requests that change
    state must carry the session's CSRF token in X-CSRF-Token."""
    header = request.headers.get("authorization", "")
    from_cookie = False
    if header.lower().startswith("bearer "):
        token = header.split(" ", 1)[1].strip()
    else:
        token = request.cookies.get(SESSION_COOKIE, "")
        from_cookie = True
    if not token:
        raise AppError(401, "unauthenticated", "Sign in to continue.")
    claims = decode_access_token(token)
    if not claims:
        raise AppError(401, "unauthenticated", "Your session has expired. Sign in again.")
    if from_cookie and request.method in UNSAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, csrf_token(claims["jti"])):
            raise AppError(403, "csrf_failed", "The request could not be verified. Reload the page and try again.")
    try:
        user = db.get(User, uuid.UUID(claims["sub"]))
    except ValueError:
        user = None
    if not user or claims.get("ver", 0) != user.token_version:
        raise AppError(401, "unauthenticated", "Your session has ended. Sign in again.")
    request.state.user_id = str(user.id)
    return user

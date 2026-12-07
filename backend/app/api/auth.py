from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import log
from app.core.ratelimit import client_ip, limiter
from app.core.security import create_access_token, hash_password, password_problem, verify_password
from app.core.session import end_session, start_session
from app.db.models import User
from app.db.session import get_db
from app.schemas import Credentials, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])
security_log = logging.getLogger("aerosage.security")


def _authenticate(body: Credentials, request: Request, db: Session) -> User:
    email = body.email.lower()
    limiter.check(f"login:{client_ip(request)}", 20)
    limiter.check(f"login-email:{email}", get_settings().login_attempts_per_minute)
    user = db.scalar(select(User).where(User.email == email))
    # verify_password runs even for unknown emails, so timing does not reveal which accounts exist
    if not verify_password(body.password, user.password_hash if user else None) or not user:
        log(security_log, "login_failed", level=logging.WARNING, ip=client_ip(request))
        raise AppError(401, "invalid_credentials", "Email or password is incorrect.")
    return user


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    limiter.check(f"register:{client_ip(request)}", 10)
    email = body.email.lower()
    if problem := password_problem(body.password, email):
        raise AppError(422, "weak_password", problem)
    if db.scalar(select(User).where(User.email == email)):
        raise AppError(409, "email_taken", "An account with this email already exists.")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    start_session(response, str(user.id), user.token_version)
    return user


@router.post("/login", response_model=UserOut)
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    user = _authenticate(body, request, db)
    start_session(response, str(user.id), user.token_version)
    return user


@router.post("/token", response_model=TokenOut)
def token(body: Credentials, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    """Bearer token for scripts such as the evaluation tools. Browsers use the session cookie instead."""
    user = _authenticate(body, request, db)
    return TokenOut(access_token=create_access_token(str(user.id), user.token_version))


@router.post("/logout", status_code=204)
def logout(response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    user.token_version += 1  # revokes every session and token issued so far
    db.commit()
    end_session(response)
    response.status_code = 204
    return response


@router.get("/session", response_model=UserOut | None)
def session(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The signed-in user, or null. Lets the page check for a session without a 401."""
    try:
        return current_user(request, db)
    except AppError:
        return None


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user

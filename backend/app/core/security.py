from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import get_settings

_N, _R, _P = 2**14, 8, 1
_DEV_SECRET = secrets.token_urlsafe(48)  # process-local fallback; tokens reset on restart in dev
_ISSUER = "aerosage"
_AUDIENCE = "aerosage-api"

# A few of the most common passwords that still pass the length rule.
_COMMON = {
    "1234567890", "12345678910", "0123456789", "qwertyuiop", "password12", "password123", "password1234",
    "iloveyou12", "1q2w3e4r5t", "qwerty1234", "abcdefghij", "aaaaaaaaaa", "letmein123", "welcome123",
    "admin12345", "passw0rd12",
}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


# Verified against when the email is unknown, so a login takes the same time either way.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, stored: str | None) -> bool:
    try:
        _, salt_b64, digest_b64 = (stored or _DUMMY_HASH).split("$")
    except ValueError:
        return False
    salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    actual = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return hmac.compare_digest(actual, expected) and stored is not None


def password_problem(password: str, email: str) -> str | None:
    lowered = password.lower()
    if lowered in _COMMON or len(set(password)) < 4:
        return "This password is too common or too simple."
    local = email.split("@", 1)[0].lower()
    if len(local) >= 4 and local in lowered:
        return "The password must not contain your email name."
    return None


def _secret() -> str:
    return get_settings().jwt_secret or _DEV_SECRET


def create_access_token(user_id: str, version: int = 0) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": user_id, "ver": version, "jti": secrets.token_urlsafe(16), "iss": _ISSUER, "aud": _AUDIENCE,
        "iat": now, "exp": now + timedelta(minutes=get_settings().jwt_ttl_minutes),
    }
    return jwt.encode(claims, _secret(), algorithm="HS256")


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, _secret(), algorithms=["HS256"], audience=_AUDIENCE, issuer=_ISSUER,
                          options={"require": ["exp", "iat", "sub", "jti"]})
    except jwt.PyJWTError:
        return None


def csrf_token(jti: str) -> str:
    """CSRF token bound to one session, so a token from another session or a planted cookie fails."""
    mac = hmac.new(_secret().encode(), f"csrf:{jti}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")

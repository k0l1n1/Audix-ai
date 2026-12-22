"""Password hashing, JWT handling and authentication dependencies."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.db.models import User

PBKDF2_ITERATIONS = 240_000
bearer_scheme = HTTPBearer(auto_error=False)


# --------------------------------------------------------------------------- #
# Password hashing (stdlib PBKDF2-SHA256, no native dependency)
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algorithm, iterations, salt, expected = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iterations)
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #
def create_access_token(user_id: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
        "iss": "voxai",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any] | None:
    """Decode a VoxAI token or a Supabase Auth token. Returns claims or None."""
    # 1) Try our own token first.
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"verify_aud": False},
        )
    except jwt.PyJWTError:
        pass

    # 2) Try Supabase JWT (HS256, aud=authenticated).
    if settings.supabase_jwt_secret:
        try:
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
            claims["_provider"] = "supabase"
            return claims
        except jwt.PyJWTError:
            return None
    return None


def get_user_from_token(db: Session, token: str) -> User | None:
    claims = decode_token(token)
    if not claims:
        return None
    user_id = claims.get("sub")
    if not user_id:
        return None
    user = db.get(User, str(user_id))
    if user is not None:
        return user if user.is_active else None

    # Supabase users exist in Auth first; create the local profile row on first use.
    if claims.get("_provider") == "supabase" and claims.get("email"):
        user = User(
            id=str(user_id),
            email=str(claims["email"]).lower(),
            full_name=str(claims.get("user_metadata", {}).get("full_name", "") or ""),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    return None


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    token: str | None = Query(default=None, include_in_schema=False),
    db: Session = Depends(get_db),
) -> User:
    raw = credentials.credentials if credentials else token
    if not raw:
        raise _unauthorized()
    user = get_user_from_token(db, raw)
    if user is None:
        raise _unauthorized("Invalid or expired token")
    request.state.user_id = user.id
    return user

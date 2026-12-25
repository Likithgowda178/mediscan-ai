from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.deps import get_current_user, get_repo
from app.core.security import create_access_token, hash_password, verify_password
from app.db.repository import Repository
from app.schemas.models import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])

MAX_FAILED_LOGINS, LOCK_SECONDS = 5, 300
_failed_logins: dict[str, list[float]] = {}   # email -> times of recent wrong passwords


def _public(user: dict) -> UserOut:
    return UserOut(id=user["id"], name=user["name"], email=user["email"], created_at=user["created_at"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, repo: Repository = Depends(get_repo)):
    email = body.email.lower()
    if repo.get_user_by_email(email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = {
        "id": uuid.uuid4().hex,
        "name": body.name,
        "email": email,
        "password_hash": hash_password(body.password),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    repo.create_user(user)
    return TokenOut(access_token=create_access_token(user["id"]), user=_public(user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, repo: Repository = Depends(get_repo)):
    email, now = body.email.lower(), time.monotonic()
    recent = [t for t in _failed_logins.get(email, []) if now - t < LOCK_SECONDS]
    if len(recent) >= MAX_FAILED_LOGINS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many wrong passwords. Please try again in 5 minutes.")
    user = repo.get_user_by_email(email)
    if not user or not verify_password(body.password, user["password_hash"]):
        _failed_logins[email] = recent + [now]
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")
    _failed_logins.pop(email, None)
    return TokenOut(access_token=create_access_token(user["id"]), user=_public(user))


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(get_current_user)):
    return _public(user)

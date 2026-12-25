"""FastAPI dependencies: repository + authenticated user."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_access_token
from app.db.repository import Repository, get_repository

_bearer = HTTPBearer(auto_error=False)


def get_repo() -> Repository:
    return get_repository()


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    repo: Repository = Depends(get_repo),
) -> dict:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user_id = decode_access_token(creds.credentials)
    user = repo.get_user_by_id(user_id) if user_id else None
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return user

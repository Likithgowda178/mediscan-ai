"""Persistence layer.

MongoDB Atlas is used when MONGODB_URI is set. Otherwise a thread-safe local JSON
file store is used so the project runs end-to-end on a laptop with no services.
Both implementations expose the same interface and always scope analyses by user_id.
"""

from __future__ import annotations

import json
import threading
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings


class Repository(ABC):
    backend_name: str = "abstract"

    # Users
    @abstractmethod
    def create_user(self, user: dict) -> dict: ...
    @abstractmethod
    def get_user_by_email(self, email: str) -> dict | None: ...
    @abstractmethod
    def get_user_by_id(self, user_id: str) -> dict | None: ...

    # Analyses (always user-scoped)
    @abstractmethod
    def insert_analysis(self, analysis: dict) -> dict: ...
    @abstractmethod
    def get_analysis(self, user_id: str, analysis_id: str) -> dict | None: ...
    @abstractmethod
    def list_analyses(self, user_id: str) -> list[dict]: ...
    @abstractmethod
    def delete_analysis(self, user_id: str, analysis_id: str) -> bool: ...

    def ping(self) -> bool:
        return True


class LocalJsonRepository(Repository):
    backend_name = "local-json"

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        if not self.path.exists():
            self._write({"users": [], "analyses": []})

    def _read(self) -> dict[str, list[dict[str, Any]]]:
        with self._lock:
            return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data: dict) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
            tmp.replace(self.path)

    def create_user(self, user: dict) -> dict:
        with self._lock:
            data = self._read()
            data["users"].append(user)
            self._write(data)
        return user

    def get_user_by_email(self, email: str) -> dict | None:
        return next((u for u in self._read()["users"] if u["email"] == email), None)

    def get_user_by_id(self, user_id: str) -> dict | None:
        return next((u for u in self._read()["users"] if u["id"] == user_id), None)

    def insert_analysis(self, analysis: dict) -> dict:
        with self._lock:
            data = self._read()
            data["analyses"].append(analysis)
            self._write(data)
        return analysis

    def get_analysis(self, user_id: str, analysis_id: str) -> dict | None:
        return next(
            (a for a in self._read()["analyses"] if a["id"] == analysis_id and a["user_id"] == user_id),
            None,
        )

    def list_analyses(self, user_id: str) -> list[dict]:
        items = [a for a in self._read()["analyses"] if a["user_id"] == user_id]
        return sorted(items, key=lambda a: a["created_at"], reverse=True)

    def delete_analysis(self, user_id: str, analysis_id: str) -> bool:
        with self._lock:
            data = self._read()
            before = len(data["analyses"])
            data["analyses"] = [
                a for a in data["analyses"] if not (a["id"] == analysis_id and a["user_id"] == user_id)
            ]
            self._write(data)
            return len(data["analyses"]) < before


class MongoRepository(Repository):
    backend_name = "mongodb"

    def __init__(self, uri: str, db_name: str):
        from pymongo import ASCENDING, DESCENDING, MongoClient

        self.client = MongoClient(uri, serverSelectionTimeoutMS=8000)
        self.db = self.client[db_name]
        self.users = self.db["users"]
        self.analyses = self.db["analyses"]
        self.users.create_index([("email", ASCENDING)], unique=True)
        self.analyses.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])

    @staticmethod
    def _clean(doc: dict | None) -> dict | None:
        if doc is None:
            return None
        doc = dict(doc)
        doc.pop("_id", None)
        return doc

    def create_user(self, user: dict) -> dict:
        self.users.insert_one({"_id": user["id"], **user})
        return user

    def get_user_by_email(self, email: str) -> dict | None:
        return self._clean(self.users.find_one({"email": email}))

    def get_user_by_id(self, user_id: str) -> dict | None:
        return self._clean(self.users.find_one({"id": user_id}))

    def insert_analysis(self, analysis: dict) -> dict:
        self.analyses.insert_one({"_id": analysis["id"], **analysis})
        return analysis

    def get_analysis(self, user_id: str, analysis_id: str) -> dict | None:
        return self._clean(self.analyses.find_one({"id": analysis_id, "user_id": user_id}))

    def list_analyses(self, user_id: str) -> list[dict]:
        cur = self.analyses.find({"user_id": user_id}).sort("created_at", -1)
        return [self._clean(d) for d in cur]

    def delete_analysis(self, user_id: str, analysis_id: str) -> bool:
        return self.analyses.delete_one({"id": analysis_id, "user_id": user_id}).deleted_count > 0

    def ping(self) -> bool:
        try:
            self.client.admin.command("ping")
            return True
        except Exception:
            return False


@lru_cache
def get_repository() -> Repository:
    s = get_settings()
    if s.mongodb_uri:
        return MongoRepository(s.mongodb_uri, s.mongodb_db)
    return LocalJsonRepository(s.storage_path / "db.json")

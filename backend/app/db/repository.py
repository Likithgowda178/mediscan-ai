"""Where users, results and files are kept.

MongoDB Atlas is used when MONGODB_URI is set, and always on Vercel, where nothing written to disk
survives. Otherwise a local folder is used (backend/storage), so the project runs on a laptop with no
services. The JSON file in it is read once at start-up; after that, reads come from memory.
Both have the same interface, and analyses are always looked up by user_id.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings


class NotSetUp(Exception):
    """The site has no database yet. The message tells its owner what to do."""


class Repository(ABC):
    backend_name: str = "abstract"

    # Users
    @abstractmethod
    def create_user(self, user: dict) -> dict: ...
    @abstractmethod
    def get_user_by_email(self, email: str) -> dict | None: ...
    @abstractmethod
    def get_user_by_id(self, user_id: str) -> dict | None: ...

    # Sign-in
    @abstractmethod
    def login_secret(self) -> str: ...                                        # signs the login tokens
    @abstractmethod
    def failed_logins(self, email: str) -> list[float]: ...                   # times of recent wrong passwords
    @abstractmethod
    def save_failed_logins(self, email: str, times: list[float]) -> None: ...

    # Analyses (always user-scoped)
    @abstractmethod
    def insert_analysis(self, analysis: dict) -> dict: ...
    @abstractmethod
    def get_analysis(self, user_id: str, analysis_id: str) -> dict | None: ...
    @abstractmethod
    def list_analyses(self, user_id: str) -> list[dict]: ...
    @abstractmethod
    def delete_analysis(self, user_id: str, analysis_id: str) -> bool: ...

    # Files. A path looks like "uploads/<user id>/<analysis id>/<name>".
    @abstractmethod
    def save_file(self, path: str, data: bytes) -> None: ...
    @abstractmethod
    def read_file(self, path: str) -> bytes | None: ...
    @abstractmethod
    def delete_files(self, folder: str) -> None: ...

    def ping(self) -> bool:
        return True


class LocalRepository(Repository):
    backend_name = "local-json"

    def __init__(self, folder: Path):
        self.folder = folder
        self.path = folder / "db.json"
        self._lock = threading.Lock()
        self._failed_logins: dict[str, list[float]] = {}
        self._data: dict[str, list[dict]] = {"users": [], "analyses": []}
        if self.path.exists():
            self._data = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, table: str, items: list[dict]) -> None:
        """Write the file first (via a temporary file), then switch the copy in memory."""
        data = {**self._data, table: items}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(self.path)
        self._data = data

    def create_user(self, user: dict) -> dict:
        with self._lock:
            self._save("users", [*self._data["users"], user])
        return user

    def get_user_by_email(self, email: str) -> dict | None:
        return next((u for u in self._data["users"] if u["email"] == email), None)

    def get_user_by_id(self, user_id: str) -> dict | None:
        return next((u for u in self._data["users"] if u["id"] == user_id), None)

    def login_secret(self) -> str:
        file = self.folder / "jwt_secret.txt"
        if not file.exists():
            file.write_text(secrets.token_urlsafe(48))
        return file.read_text()

    def failed_logins(self, email: str) -> list[float]:
        return self._failed_logins.get(email, [])

    def save_failed_logins(self, email: str, times: list[float]) -> None:
        self._failed_logins[email] = times

    def insert_analysis(self, analysis: dict) -> dict:
        with self._lock:
            self._save("analyses", [*self._data["analyses"], analysis])
        return analysis

    def get_analysis(self, user_id: str, analysis_id: str) -> dict | None:
        return next((a for a in self.list_analyses(user_id) if a["id"] == analysis_id), None)

    def list_analyses(self, user_id: str) -> list[dict]:
        items = [a for a in self._data["analyses"] if a["user_id"] == user_id]
        return sorted(items, key=lambda a: a["created_at"], reverse=True)

    def delete_analysis(self, user_id: str, analysis_id: str) -> bool:
        with self._lock:
            keep = [a for a in self._data["analyses"] if (a["user_id"], a["id"]) != (user_id, analysis_id)]
            deleted = len(keep) < len(self._data["analyses"])
            if deleted:
                self._save("analyses", keep)
            return deleted

    def save_file(self, path: str, data: bytes) -> None:
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def read_file(self, path: str) -> bytes | None:
        file = self.folder / path
        return file.read_bytes() if file.exists() else None

    def delete_files(self, folder: str) -> None:
        shutil.rmtree(self.folder / folder, ignore_errors=True)


class MongoRepository(Repository):
    backend_name = "mongodb"

    def __init__(self, client, db_name: str):
        import gridfs

        self.db = client[db_name]
        self.files = gridfs.GridFS(self.db)
        self.db.users.create_index("email", unique=True)
        self.db.analyses.create_index([("user_id", 1), ("created_at", -1)])

    @staticmethod
    def _clean(doc: dict | None) -> dict | None:
        return doc and {k: v for k, v in doc.items() if k != "_id"}

    def create_user(self, user: dict) -> dict:
        self.db.users.insert_one({"_id": user["id"], **user})
        return user

    def get_user_by_email(self, email: str) -> dict | None:
        return self._clean(self.db.users.find_one({"email": email}))

    def get_user_by_id(self, user_id: str) -> dict | None:
        return self._clean(self.db.users.find_one({"_id": user_id}))

    def login_secret(self) -> str:
        # Written only if there is none yet, so servers that start together end up with the same one.
        self.db.settings.update_one({"_id": "login_secret"},
                                    {"$setOnInsert": {"value": secrets.token_urlsafe(48)}}, upsert=True)
        return self.db.settings.find_one({"_id": "login_secret"})["value"]

    def failed_logins(self, email: str) -> list[float]:
        return (self.db.failed_logins.find_one({"_id": email}) or {}).get("times", [])

    def save_failed_logins(self, email: str, times: list[float]) -> None:
        if times:
            self.db.failed_logins.update_one({"_id": email}, {"$set": {"times": times}}, upsert=True)
        else:
            self.db.failed_logins.delete_one({"_id": email})

    def insert_analysis(self, analysis: dict) -> dict:
        self.db.analyses.insert_one({"_id": analysis["id"], **analysis})
        return analysis

    def get_analysis(self, user_id: str, analysis_id: str) -> dict | None:
        return self._clean(self.db.analyses.find_one({"_id": analysis_id, "user_id": user_id}))

    def list_analyses(self, user_id: str) -> list[dict]:
        return [self._clean(d) for d in self.db.analyses.find({"user_id": user_id}).sort("created_at", -1)]

    def delete_analysis(self, user_id: str, analysis_id: str) -> bool:
        return self.db.analyses.delete_one({"_id": analysis_id, "user_id": user_id}).deleted_count > 0

    def save_file(self, path: str, data: bytes) -> None:
        self.files.put(data, filename=path)

    def read_file(self, path: str) -> bytes | None:
        file = self.files.find_one({"filename": path})
        return file.read() if file else None

    def delete_files(self, folder: str) -> None:
        for file in self.files.find({"filename": {"$regex": f"^{re.escape(folder)}/"}}):
            self.files.delete(file._id)

    def ping(self) -> bool:
        try:
            self.db.command("ping")
            return True
        except Exception:
            return False


@lru_cache
def get_repository() -> Repository:
    s = get_settings()
    if s.mongodb_uri:
        from pymongo import MongoClient

        return MongoRepository(MongoClient(s.mongodb_uri, serverSelectionTimeoutMS=8000), s.mongodb_db)
    if s.vercel:
        raise NotSetUp("This site has no database yet. Its owner needs to connect MongoDB Atlas to the Vercel project "
                       "(this adds MONGODB_URI) and then redeploy.")
    return LocalRepository(s.storage_path)

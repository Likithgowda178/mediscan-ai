import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
SAMPLES = ROOT / "sample_data"


@pytest.fixture(scope="session", autouse=True)
def isolated_env(tmp_path_factory):
    """Files in a temporary folder, no Gemini, no real MongoDB."""
    tmp = tmp_path_factory.mktemp("storage")
    os.environ.update(STORAGE_DIR=str(tmp), MONGODB_URI="", GEMINI_API_KEY="", JWT_SECRET="test-secret-" + "x" * 40)
    if not (SAMPLES / "lft_report.pdf").exists():
        import runpy

        runpy.run_path(str(ROOT / "ml_pipelines" / "fixtures" / "generate_fixtures.py"), run_name="__main__")
    yield


@pytest.fixture(scope="session")
def mongo():
    """The MongoDB storage on an in-memory stand-in. Set TEST_MONGODB_URI to use a real server instead."""
    from app.db.repository import MongoRepository

    if uri := os.environ.get("TEST_MONGODB_URI"):
        from pymongo import MongoClient

        return MongoRepository(MongoClient(uri), f"mediscan_test_{os.getpid()}")
    import mongomock.gridfs

    mongomock.gridfs.enable_gridfs_integration()
    return MongoRepository(mongomock.MongoClient(), "test")


@pytest.fixture(params=["local folder", "mongodb"])
def client(request):
    """Every API test runs twice: with the laptop storage, and with the storage used on Vercel."""
    from fastapi.testclient import TestClient

    from app.core.deps import get_repo
    from app.main import app

    if request.param == "mongodb":
        store = request.getfixturevalue("mongo")
        app.dependency_overrides[get_repo] = lambda: store
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def auth(client):
    import uuid

    r = client.post("/api/auth/register", json={"name": "Tester", "email": f"t{uuid.uuid4().hex[:8]}@example.com",
                                                "password": "password123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

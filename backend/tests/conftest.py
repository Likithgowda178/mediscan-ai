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
    """Local JSON store in a temp dir, no Gemini, no Mongo."""
    tmp = tmp_path_factory.mktemp("storage")
    os.environ.update(STORAGE_DIR=str(tmp), MONGODB_URI="", GEMINI_API_KEY="", JWT_SECRET="test-secret-" + "x" * 40)
    from app.core.config import get_settings
    from app.db.repository import get_repository

    get_settings.cache_clear()
    get_repository.cache_clear()
    if not (SAMPLES / "lft_report.pdf").exists():
        import runpy

        runpy.run_path(str(ROOT / "ml_pipelines" / "fixtures" / "generate_fixtures.py"), run_name="__main__")
    yield


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture()
def auth(client):
    import uuid

    r = client.post("/api/auth/register", json={"name": "Tester", "email": f"t{uuid.uuid4().hex[:8]}@example.com",
                                                "password": "password123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

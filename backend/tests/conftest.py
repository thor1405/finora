"""Test configuration.

Environment is configured *before* the app is imported so cached settings,
client and crypto keys all point at an isolated, throwaway MongoDB database.

Needs a MongoDB replica set (transactions). Locally:
    mongod --replSet rs0 --port 27018 --dbpath <dir>   then   rs.initiate()
Override with FINORA_TEST_MONGODB_URI.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

from cryptography.fernet import Fernet

_DB_NAME = f"finora_test_{uuid.uuid4().hex[:10]}"
os.environ.update(
    {
        "FINORA_ENVIRONMENT": "test",
        "FINORA_MONGODB_URI": os.environ.get("FINORA_TEST_MONGODB_URI")
        or "mongodb://127.0.0.1:27018/?replicaSet=rs0&directConnection=true",
        "FINORA_MONGODB_DB": _DB_NAME,
        "FINORA_SCHEDULER_ENABLED": "false",
        "FINORA_FX_PROVIDER_URL": "",
        "FINORA_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
        "FINORA_SESSION_SECRET": "test-session-secret-" + "x" * 40,
        "FINORA_REDIS_URL": "",
        "FINORA_COOKIE_SECURE": "false",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.rate_limit import get_rate_limiter  # noqa: E402
from app.db.migrations import run_migrations  # noqa: E402
from app.db.mongo import get_client, get_database  # noqa: E402
from app.main import app  # noqa: E402

STRONG_PASSWORD = "correct horse battery staple"


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    database = get_database()
    run_migrations(database)
    yield
    get_client().drop_database(_DB_NAME)


@pytest.fixture(autouse=True)
def _fresh_db() -> Iterator[None]:
    database = get_database()
    for name in database.list_collection_names():
        if name != "_migrations" and not name.startswith("system."):
            database[name].delete_many({})
    get_rate_limiter().reset()
    yield


@pytest.fixture
def db():
    return get_database()


class ApiClient(TestClient):
    """TestClient that echoes the CSRF cookie in the header, like the real frontend."""

    def request(self, method, url, *args, **kwargs):  # type: ignore[override]
        csrf = self.cookies.get("finora_csrf")
        if csrf and method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", csrf)
            kwargs["headers"] = headers
        return super().request(method, url, *args, **kwargs)


@pytest.fixture
def client() -> ApiClient:
    return ApiClient(app)


@pytest.fixture
def make_client():
    def factory() -> ApiClient:
        return ApiClient(app)

    return factory


def register(client: TestClient, email: str = "asha@example.com", password: str = STRONG_PASSWORD, **extra):
    return client.post("/api/v1/auth/register", json={"email": email, "password": password, **extra})


@pytest.fixture
def user_client(client: ApiClient) -> ApiClient:
    resp = register(client, full_name="Asha Rao")
    assert resp.status_code == 201, resp.text
    return client

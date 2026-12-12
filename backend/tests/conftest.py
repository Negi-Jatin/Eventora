from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import create_admin
from app.main import create_app


@pytest.fixture
def event_api(tmp_path, monkeypatch):
    database = tmp_path / "events.sqlite3"
    monkeypatch.setenv("BOOKING_DATABASE_URL", f"sqlite:///{database}")
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    password = "a-long-test-password"
    monkeypatch.setattr("sys.argv", ["create_admin", "admin@example.com"])
    monkeypatch.setattr(create_admin, "getpass", lambda _: password)
    create_admin.main()
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/auth/login", json={"email": "admin@example.com", "password": password}
        )
        yield client, {"Authorization": f"Bearer {login.json()['access_token']}"}, database


@pytest.fixture
def buyer(event_api):
    client, _, _ = event_api
    credentials = {"email": "buyer@example.com", "password": "a-long-test-password"}
    account = client.post("/api/auth/register", json=credentials).json()
    token = client.post("/api/auth/login", json=credentials).json()["access_token"]
    return account["id"], {"Authorization": f"Bearer {token}"}

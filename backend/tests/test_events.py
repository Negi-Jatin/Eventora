import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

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
def event_details():
    tokyo = timezone(timedelta(hours=9))
    return {
        "event_code": "TOKYO-MUSIC-01",
        "name": "Tokyo Music Night",
        "venue": "Tokyo",
        "category": "concert",
        "starts_at": (datetime.now(tokyo) + timedelta(days=30)).isoformat(),
        "time_zone": "Asia/Tokyo",
        "ticket_price_paise": 49950,
        "seats_available": 1,
    }


def test_admin_creates_event_with_random_id_and_utc_start(event_api, event_details):
    client, headers, database = event_api
    first = client.post("/api/events", json=event_details, headers=headers)
    assert first.status_code == 201
    event = first.json()
    assert UUID(event["id"]).version == 4
    expected_utc = datetime.fromisoformat(event_details["starts_at"]).astimezone(timezone.utc)
    result_start = datetime.fromisoformat(event["starts_at"])
    assert result_start.utcoffset() == timedelta(0)
    assert result_start == expected_utc
    assert {key: event[key] for key in event_details if key != "starts_at"} == {
        key: value for key, value in event_details.items() if key != "starts_at"
    }

    second = client.post(
        "/api/events", headers=headers, json={**event_details, "event_code": "NY-MUSIC-01",
        "starts_at": f"{datetime.now().year + 1}-07-20T19:00:00-04:00",
        "time_zone": "America/New_York"},
    )
    assert second.status_code == 201
    assert UUID(second.json()["id"]).version == 4
    assert second.json()["id"] != event["id"]
    assert datetime.fromisoformat(second.json()["starts_at"]).hour == 23

    with sqlite3.connect(database) as connection:
        saved = connection.execute("SELECT starts_at, ticket_price_paise FROM events WHERE id = ?",
                                   (event["id"],)).fetchone()
    assert datetime.fromisoformat(saved[0]) == expected_utc.replace(tzinfo=None)
    assert saved[1] == 49950


def test_create_event_requires_admin(event_api, event_details):
    client, _, _ = event_api
    assert client.post("/api/events", json=event_details).status_code == 401
    assert client.post("/api/events", json=event_details,
                       headers={"Authorization": "Bearer invalid"}).status_code == 401
    credentials = {"email": "sam@example.com", "password": "a-long-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    token = client.post("/api/auth/login", json=credentials).json()["access_token"]
    assert client.post("/api/events", json=event_details,
                       headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_duplicate_event_code_is_rejected(event_api, event_details):
    client, headers, database = event_api
    assert client.post("/api/events", json=event_details, headers=headers).status_code == 201
    duplicate = client.post("/api/events", json=event_details, headers=headers)
    assert duplicate.status_code == 409
    assert "event code" in duplicate.json()["detail"].lower()
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


@pytest.mark.parametrize(("field", "value"), [
    ("starts_at", "2000-01-01T19:00:00+09:00"),
    ("starts_at", "2099-01-01T19:00:00"),
    ("time_zone", "Invalid/Zone"),
    ("time_zone", "America/New_York"),
    ("ticket_price_paise", -1),
    ("ticket_price_paise", 499.5),
    ("seats_available", 0),
    ("seats_available", -5),
    ("seats_available", 1.5),
], ids=["past", "missing-offset", "unknown-zone", "offset-mismatch",
        "negative-price", "fractional-price", "zero-seats", "negative-seats", "fractional-seats"])
def test_invalid_event_fields_are_rejected(event_api, event_details, field, value):
    client, headers, database = event_api
    response = client.post("/api/events", json={**event_details, field: value}, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0

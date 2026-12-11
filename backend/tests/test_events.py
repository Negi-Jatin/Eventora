import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import create_admin, events
from app.main import create_app
from app.models import Event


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


@pytest.fixture
def upcoming_events(event_api, monkeypatch):
    client, _, _ = event_api
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(events, "datetime", FrozenDatetime)
    starts = [
        ("later", datetime(2030, 1, 1, 8, tzinfo=ZoneInfo("America/New_York")), 2),
        ("now", now, 1),
        ("past", now - timedelta(seconds=1), 1),
        ("sold-out", datetime(2030, 1, 1, 21, 30, tzinfo=ZoneInfo("Asia/Tokyo")), 0),
        ("same-time", now + timedelta(minutes=30), 3),
    ]
    with client.app.state.session_factory() as session:
        for code, start, seats in starts:
            session.add(Event(
                id=str(uuid4()),
                event_code=code,
                name=code,
                venue="Test venue",
                category="concert",
                starts_at=start.astimezone(timezone.utc).replace(tzinfo=None),
                time_zone=str(start.tzinfo),
                ticket_price_paise=49950,
                seats_available=seats,
            ))
        session.commit()


def test_lists_upcoming_events_in_stable_order(event_api, upcoming_events):
    client, headers, _ = event_api
    response = client.get("/api/events", headers=headers)
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 3
    assert {item["event_code"] for item in items[:2]} == {"sold-out", "same-time"}
    assert items[0]["id"] < items[1]["id"]
    assert items[2]["event_code"] == "later"
    assert items[0]["starts_at"] == items[1]["starts_at"] == "2030-01-01T12:30:00Z"
    sold_out = next(item for item in items if item["event_code"] == "sold-out")
    assert sold_out["seats_available"] == 0
    assert sold_out["time_zone"] == "Asia/Tokyo"
    assert sold_out["ticket_price_paise"] == 49950


def test_regular_user_can_list_events_and_empty_list_returns_200(event_api):
    client, _, _ = event_api
    credentials = {"email": "sam@example.com", "password": "a-long-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    token = client.post("/api/auth/login", json=credentials).json()["access_token"]
    response = client.get("/api/events", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == []


def test_list_rejects_missing_invalid_and_expired_tokens(event_api):
    client, admin_headers, _ = event_api
    secret = client.app.state.jwt_secret
    admin_token = admin_headers["Authorization"].split()[1]
    claims = jwt.decode(admin_token, secret, algorithms=["HS256"])
    claims["exp"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    expired = jwt.encode(claims, secret, algorithm="HS256")
    assert client.get("/api/events").status_code == 401
    for token in ("invalid", expired):
        response = client.get("/api/events", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


def test_list_can_paginate_in_sorted_order(event_api, upcoming_events):
    client, headers, _ = event_api
    items = client.get("/api/events", headers=headers).json()
    page = client.get("/api/events", params={"limit": 1, "offset": 1}, headers=headers)
    assert page.status_code == 200
    assert page.json() == items[1:2]
    beyond_end = client.get("/api/events", params={"offset": 50}, headers=headers)
    assert beyond_end.status_code == 200
    assert beyond_end.json() == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_list_rejects_invalid_pagination(event_api, params):
    client, headers, _ = event_api
    assert client.get("/api/events", params=params, headers=headers).status_code == 422


def test_search_without_filters_matches_upcoming_list(event_api, upcoming_events):
    client, headers, _ = event_api
    search = client.get("/api/events/search", headers=headers)
    assert search.status_code == 200
    assert search.json() == client.get("/api/events", headers=headers).json()
    assert client.get("/api/events/search").status_code == 401


def test_search_combines_filters_before_paging(event_api, upcoming_events):
    client, headers, _ = event_api
    with client.app.state.session_factory() as session:
        session.execute(
            update(Event).where(Event.event_code.in_(("sold-out", "same-time"))).values(
                name="Zürich 100%_Live", venue="Zürich Hall", category="Concert",
            )
        )
        session.commit()
    queries = {
        "name": "100%_live",
        "venue": "ZÜRICH",
        "category": "CONCERT",
        "starts_from": "2030-01-01T21:30:00+09:00",
        "starts_before": "2030-01-01T22:00:00+09:00",
        "min_price_paise": 49950,
        "max_price_paise": 49950,
    }
    response = client.get("/api/events/search", params=queries, headers=headers)
    assert response.status_code == 200
    matches = response.json()
    assert {event["event_code"] for event in matches} == {"sold-out", "same-time"}
    assert matches[0]["id"] < matches[1]["id"]
    assert any(event["seats_available"] == 0 for event in matches)
    literal = client.get("/api/events/search", params={"name": "%_"}, headers=headers)
    assert literal.status_code == 200
    assert literal.json() == matches
    page = client.get(
        "/api/events/search", params={**queries, "limit": 1, "offset": 1}, headers=headers
    )
    assert page.status_code == 200
    assert page.json() == matches[1:]
    for changed_filter in (
        {"category": "con"},
        {"name": "%x_"},
        {"name": "100%_missing"},
        {"min_price_paise": 49951, "max_price_paise": 49951},
        {"starts_from": "2030-01-01T12:00:00Z", "starts_before": "2030-01-01T12:30:00Z"},
    ):
        empty = client.get(
            "/api/events/search", params={**queries, **changed_filter}, headers=headers
        )
        assert empty.status_code == 200
        assert empty.json() == []


@pytest.mark.parametrize("params", [
    {"venue": "   "},
    {"starts_from": "2030-01-01T12:30:00"},
    {"starts_from": "123456"},
    {"starts_from": "2030-01-01T13:30:00Z", "starts_before": "2030-01-01T13:30:00Z"},
    {"starts_from": "2030-01-02T13:30:00Z", "starts_before": "2030-01-01T13:30:00Z"},
    {"min_price_paise": 501, "max_price_paise": 500},
    {"min_price_paise": -1},
    {"max_price_paise": "499.5"},
    {"limit": 101},
])
def test_search_rejects_invalid_filters(event_api, params):
    client, headers, _ = event_api
    assert client.get("/api/events/search", params=params, headers=headers).status_code == 422


def test_search_returns_safe_error_when_database_query_fails(event_api, monkeypatch):
    client, headers, _ = event_api

    def fail_query(*args, **kwargs):
        raise OperationalError("SELECT ...", {}, sqlite3.OperationalError("database is locked"))

    monkeypatch.setattr(Session, "scalars", fail_query)
    response = client.get("/api/events/search", headers=headers)
    assert response.status_code == 503
    assert response.json() == {"detail": "Events are temporarily unavailable."}

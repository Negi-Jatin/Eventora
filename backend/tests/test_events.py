import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app import events
from app.models import Booking, Event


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


def test_new_event_has_no_cancellation_timestamp(event_api, event_details):
    client, headers, database = event_api
    response = client.post("/api/events", json=event_details, headers=headers)
    assert response.status_code == 201
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT cancelled_at FROM events WHERE id = ?", (response.json()["id"],)
        ).fetchone()
    assert row == (None,)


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
    ("cancelled_at", "2026-12-01T10:00:00Z"),
], ids=["past", "missing-offset", "unknown-zone", "offset-mismatch",
        "negative-price", "fractional-price", "zero-seats", "negative-seats", "fractional-seats",
        "client-cancellation"])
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


def test_list_excludes_cancelled_events_before_pagination(event_api, upcoming_events):
    client, headers, _ = event_api
    with client.app.state.session_factory() as session:
        session.execute(
            update(Event).where(Event.event_code == "same-time").values(
                starts_at=datetime(2030, 1, 1, 12, 15),
                cancelled_at=datetime(2030, 1, 1, 11),
            )
        )
        session.commit()

    response = client.get("/api/events", headers=headers)
    assert response.status_code == 200
    assert [item["event_code"] for item in response.json()] == ["sold-out", "later"]
    for offset, code in enumerate(["sold-out", "later"]):
        page = client.get("/api/events", params={"limit": 1, "offset": offset}, headers=headers)
        assert page.status_code == 200
        assert [item["event_code"] for item in page.json()] == [code]


def test_list_is_empty_when_every_upcoming_event_is_cancelled(event_api, upcoming_events):
    client, headers, _ = event_api
    with client.app.state.session_factory() as session:
        session.execute(update(Event).values(cancelled_at=datetime(2030, 1, 1, 11)))
        session.commit()
    response = client.get("/api/events", headers=headers)
    assert response.status_code == 200
    assert response.json() == []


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


@pytest.fixture
def search_with_cancellation(event_api, upcoming_events):
    client, headers, _ = event_api
    with client.app.state.session_factory() as session:
        session.execute(
            update(Event).where(Event.event_code == "same-time").values(
                name="Rock Concert",
                starts_at=datetime(2030, 1, 1, 12, 15),
                cancelled_at=datetime(2030, 1, 1, 11),
            )
        )
        session.commit()
    return client, headers


@pytest.mark.parametrize("params", [
    {},
    {"venue": "Test venue"},
    {"category": "concert"},
    {"min_price_paise": 49950, "max_price_paise": 49950},
    {"starts_from": "2030-01-01T12:00:00Z", "starts_before": "2030-01-01T14:00:00Z"},
    {
        "venue": "test", "category": "Concert", "max_price_paise": 50000,
        "starts_from": "2030-01-01T12:00:00Z",
    },
], ids=["unfiltered", "venue", "category", "price", "date", "combined"])
def test_search_excludes_cancelled_but_keeps_sold_out_events(search_with_cancellation, params):
    client, headers = search_with_cancellation
    response = client.get("/api/events/search", params=params, headers=headers)
    assert response.status_code == 200
    items = response.json()
    assert [item["event_code"] for item in items] == ["sold-out", "later"]
    assert items[0]["seats_available"] == 0


def test_search_returns_empty_when_only_cancelled_events_match(search_with_cancellation):
    client, headers = search_with_cancellation
    response = client.get("/api/events/search", params={"name": "Rock Concert"}, headers=headers)
    assert response.status_code == 200
    assert response.json() == []


def test_search_removes_cancelled_events_before_pagination(search_with_cancellation):
    client, headers = search_with_cancellation
    for offset, expected in enumerate([["sold-out"], ["later"], []]):
        params = {"category": "concert", "limit": 1, "offset": offset}
        response = client.get("/api/events/search", params=params, headers=headers)
        assert response.status_code == 200
        assert [item["event_code"] for item in response.json()] == expected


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


@pytest.fixture
def editable_events(event_api, upcoming_events):
    client, _, _ = event_api
    with client.app.state.session_factory() as session:
        return {
            event.event_code: event.id
            for event in session.query(Event).all()
        }


@pytest.mark.parametrize("changes", [
    {"name": "Changed"},
    {"starts_at": "2030-01-02T09:00:00-05:00"},
])
def test_patch_blocks_cancelled_event_edits(event_api, editable_events, changes):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    cancelled_at = datetime(2030, 1, 1, 11)
    with client.app.state.session_factory() as session:
        event = session.get(Event, event_id)
        event.cancelled_at = cancelled_at
        session.commit()
        original = (event.name, event.starts_at, event.cancelled_at)

    response = client.patch(f"/api/events/{event_id}", json=changes, headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"] == "Cancelled events cannot be edited."
    with client.app.state.session_factory() as session:
        saved = session.get(Event, event_id)
        assert (saved.name, saved.starts_at, saved.cancelled_at) == original


def test_patch_rechecks_cancellation_at_write_time(event_api, editable_events, monkeypatch):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    cancelled_at = datetime(2030, 1, 1, 12)
    original_get = Session.get

    def cancel_after_read(session, model, *args, **kwargs):
        record = original_get(session, model, *args, **kwargs)
        if model is Event:
            with client.app.state.session_factory() as other:
                other.execute(update(Event).where(Event.id == event_id).values(cancelled_at=cancelled_at))
                other.commit()
        return record

    with monkeypatch.context() as patch:
        patch.setattr(Session, "get", cancel_after_read)
        response = client.patch(
            f"/api/events/{event_id}", json={"name": "Changed"}, headers=headers
        )
    assert response.status_code == 409
    with client.app.state.session_factory() as session:
        saved = session.get(Event, event_id)
        assert saved.name == "later"
        assert saved.cancelled_at == cancelled_at


@pytest.fixture
def replacement(event_details):
    event_details.pop("seats_available")
    return {**event_details, "starts_at": "2030-01-02T19:00:00+09:00", "ticket_price_paise": 0}


def test_put_replaces_event_details_and_keeps_inventory(event_api, editable_events, replacement):
    client, admin, _ = event_api
    event_id = editable_events["sold-out"]
    response = client.put(f"/api/events/{event_id}", headers=admin, json=replacement)
    assert response.status_code == 200
    assert response.json() == {
        **replacement, "id": event_id, "seats_available": 0, "starts_at": "2030-01-02T10:00:00Z",
        "description": None, "poster_url": None,
    }
    assert response.json() in client.get("/api/events", headers=admin).json()


def test_put_requires_all_editable_fields_only(event_api, editable_events, replacement):
    client, admin, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    before = client.get("/api/events", headers=admin).json()
    for key in replacement:
        incomplete = replacement.copy()
        del incomplete[key]
        assert client.put(url, headers=admin, json=incomplete).status_code == 422
    for invalid in ({"seats_available": 10}, {"cancelled_at": None}, {"id": str(uuid4())},
                    {"time_zone": "America/New_York"}, {"ticket_price_paise": -1}):
        assert client.put(url, headers=admin, json={**replacement, **invalid}).status_code == 422
    duplicate = {**replacement, "event_code": "sold-out"}
    assert client.put(url, headers=admin, json=duplicate).status_code == 409
    assert client.get("/api/events", headers=admin).json() == before


def test_put_requires_admin_and_active_event(event_api, editable_events, replacement, buyer):
    client, admin, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    assert client.put(url, json=replacement).status_code == 401
    assert client.put(url, headers=buyer[1], json=replacement).status_code == 403
    with client.app.state.session_factory() as session:
        session.get(Event, editable_events["later"]).cancelled_at = datetime(2030, 1, 1, 11)
        session.commit()
    assert client.put(url, headers=admin, json=replacement).status_code == 409
    for event_id, status in [(editable_events["now"], 409), (uuid4(), 404), ("bad", 422)]:
        assert client.put(f"/api/events/{event_id}", headers=admin, json=replacement).status_code == status


def test_patch_changes_only_sent_fields(event_api, editable_events):
    client, headers, _ = event_api
    event_id = editable_events["sold-out"]
    url = f"/api/events/{event_id}"
    original = next(
        item for item in client.get("/api/events", headers=headers).json()
        if item["id"] == event_id
    )

    response = client.patch(url, json={"venue": "New venue", "ticket_price_paise": 50100},
                            headers=headers)
    assert response.status_code == 200
    expected = {**original, "venue": "New venue", "ticket_price_paise": 50100}
    assert response.json() == expected
    assert expected["seats_available"] == 0
    assert expected in client.get("/api/events", headers=headers).json()


def test_patch_requires_admin_and_valid_existing_id(event_api, editable_events):
    client, headers, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    details = {"name": "Updated event"}
    assert client.patch(url, json=details).status_code == 401
    assert client.patch(url, json=details,
                        headers={"Authorization": "Bearer invalid"}).status_code == 401
    credentials = {"email": "sam@example.com", "password": "a-long-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    token = client.post("/api/auth/login", json=credentials).json()["access_token"]
    assert client.patch(url, json=details,
                        headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert client.patch("/api/events/bad-id", json=details, headers=headers).status_code == 422
    assert client.patch(f"/api/events/{uuid4()}", json=details, headers=headers).status_code == 404


@pytest.mark.parametrize("event_code", ["past", "now"])
def test_started_event_cannot_be_edited_or_rescheduled(event_api, editable_events, event_code):
    client, headers, _ = event_api
    response = client.patch(
        f"/api/events/{editable_events[event_code]}",
        json={"name": "Rescheduled", "starts_at": "2030-01-02T12:00:00Z"},
        headers=headers,
    )
    assert response.status_code == 409
    with client.app.state.session_factory() as session:
        assert session.get(Event, editable_events[event_code]).name == event_code


def test_update_accepts_own_event_code_and_rejects_duplicate_atomically(
    event_api, editable_events
):
    client, headers, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    same_code = client.patch(url, json={"event_code": "later"}, headers=headers)
    assert same_code.status_code == 200
    duplicate = client.patch(url, json={"event_code": "sold-out", "name": "Should not save"},
                             headers=headers)
    assert duplicate.status_code == 409
    assert "event code" in duplicate.json()["detail"].lower()
    with client.app.state.session_factory() as session:
        saved = session.get(Event, editable_events["later"])
        assert (saved.event_code, saved.name) == ("later", "later")


@pytest.mark.parametrize("details", [
    {},
    {"name": " "},
    {"name": None},
    {"seats_available": 50},
    {"id": "different-id"},
    {"cancelled_at": None},
    {"cancelled_at": "2030-01-01T11:00:00Z"},
    {"ticket_price_paise": -1},
    {"ticket_price_paise": 4.5},
    {"starts_at": "2030-01-03T08:00:00"},
    {"starts_at": "2030-01-01T06:00:00-05:00"},
    {"starts_at": "2030-01-01T07:00:00-05:00"},
    {"starts_at": "2030-01-03T08:00:00+09:00"},
    {"time_zone": "Invalid/Zone"},
])
def test_patch_rejects_invalid_fields_without_changing_event(
    event_api, editable_events, details
):
    client, headers, _ = event_api
    before = client.get("/api/events", headers=headers).json()
    response = client.patch(f"/api/events/{editable_events['later']}", json=details,
                            headers=headers)
    assert response.status_code == 422
    assert client.get("/api/events", headers=headers).json() == before


def test_patch_updates_schedule_and_preserves_instant_for_timezone_only_change(
    event_api, editable_events
):
    client, headers, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    start_only = client.patch(url, json={"starts_at": "2030-01-02T09:00:00-05:00"},
                              headers=headers)
    assert start_only.status_code == 200
    assert start_only.json()["starts_at"] == "2030-01-02T14:00:00Z"

    zone_only = client.patch(url, json={"time_zone": "Asia/Tokyo"}, headers=headers)
    assert zone_only.status_code == 200
    assert zone_only.json()["starts_at"] == start_only.json()["starts_at"]
    assert zone_only.json()["time_zone"] == "Asia/Tokyo"

    both = client.patch(url, json={
        "starts_at": "2030-01-03T19:00:00+01:00", "time_zone": "Europe/Paris",
    }, headers=headers)
    assert both.status_code == 200
    assert both.json()["starts_at"] == "2030-01-03T18:00:00Z"
    assert both.json()["time_zone"] == "Europe/Paris"


@pytest.mark.parametrize("failure", ["read", "commit"])
def test_patch_handles_database_failure_without_saving_changes(
    event_api, editable_events, monkeypatch, failure
):
    client, headers, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    original_get = Session.get

    def unavailable():
        return OperationalError("UPDATE ...", {}, sqlite3.OperationalError("database is locked"))

    def fail_event_read(session, model, *args, **kwargs):
        if model is Event:
            raise unavailable()
        return original_get(session, model, *args, **kwargs)

    def fail_commit(session):
        raise unavailable()

    with monkeypatch.context() as patch:
        if failure == "read":
            patch.setattr(Session, "get", fail_event_read)
        else:
            patch.setattr(Session, "commit", fail_commit)
        response = client.patch(url, json={"name": "Should not save"}, headers=headers)
    assert response.status_code == 503
    assert response.json() == {"detail": "Database is temporarily unavailable."}

    with client.app.state.session_factory() as session:
        assert session.get(Event, editable_events["later"]).name == "later"
    retry = client.patch(url, json={"name": "Retry succeeded"}, headers=headers)
    assert retry.status_code == 200
    assert retry.json()["name"] == "Retry succeeded"


def add_booking(session, event_id, status="confirmed"):
    booking = Booking(
        user_id=1, event_id=event_id, ticket_count=2, total_price_paise=99900,
        status=status, cancelled_at=datetime(2030, 1, 1, 11) if status == "cancelled" else None,
    )
    session.add(booking)
    session.commit()
    return booking.id


def test_delete_requires_admin_and_existing_uuid(event_api, editable_events):
    client, headers, _ = event_api
    url = f"/api/events/{editable_events['later']}"
    expired = jwt.encode({"sub": "1", "exp": 1}, client.app.state.jwt_secret, algorithm="HS256")
    assert client.delete(url).status_code == 401
    for token in ("invalid", expired):
        assert client.delete(url, headers={"Authorization": f"Bearer {token}"}).status_code == 401
    credentials = {"email": "sam@example.com", "password": "a-long-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    token = client.post("/api/auth/login", json=credentials).json()["access_token"]
    assert client.delete(url, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert client.delete("/api/events/bad-id", headers=headers).status_code == 422
    assert client.delete(f"/api/events/{uuid4()}", headers=headers).status_code == 404


def test_delete_blocks_past_and_exact_start(event_api, editable_events):
    client, headers, _ = event_api
    for code in ("past", "now"):
        event_id = editable_events[code]
        assert client.delete(f"/api/events/{event_id}", headers=headers).status_code == 409
        with client.app.state.session_factory() as session:
            assert session.get(Event, event_id).cancelled_at is None


@pytest.mark.parametrize("history", [None, "confirmed", "cancelled"])
def test_delete_preserves_history_and_hides_event(event_api, editable_events, event_details, history):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}"
    if history:
        with client.app.state.session_factory() as session:
            booking_id = add_booking(session, event_id, history)
    response = client.delete(url, headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    for path in ("/api/events", "/api/events/search?name=later"):
        result = client.get(path, headers=headers)
        assert result.status_code == 200
        assert all(item["id"] != event_id for item in result.json())
    assert client.delete(url, headers=headers).status_code == (409 if history else 404)
    with client.app.state.session_factory() as session:
        event = session.get(Event, event_id)
        if history:
            assert event.cancelled_at == datetime(2030, 1, 1, 12)
            assert event.seats_available == 2
            booking = session.get(Booking, booking_id)
            assert (booking.status, booking.ticket_count, booking.total_price_paise) == (history, 2, 99900)
        else:
            assert event is None
    replacement = client.post("/api/events", headers=headers, json={
        **event_details, "event_code": "later", "starts_at": "2031-01-01T19:00:00+09:00",
    })
    assert replacement.status_code == (409 if history else 201)
    if not history:
        assert replacement.json()["id"] != event_id


@pytest.mark.parametrize("booked", [False, True])
def test_concurrent_deletes_only_succeed_once(event_api, editable_events, booked):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    if booked:
        with client.app.state.session_factory() as session:
            add_booking(session, event_id)
    start = Barrier(2, timeout=10)

    def delete():
        start.wait()
        return client.delete(f"/api/events/{event_id}", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(delete) for _ in range(2)]
        assert sorted(request.result() for request in requests) == [204, 409 if booked else 404]


def test_delete_racing_booking_never_orphans_history(event_api, editable_events):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    start = Barrier(2, timeout=10)

    def book():
        with client.app.state.session_factory() as session:
            start.wait()
            try:
                return add_booking(session, event_id)
            except IntegrityError as error:
                assert error.orig.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY
                return None

    with ThreadPoolExecutor(max_workers=1) as pool:
        booking = pool.submit(book)
        start.wait()
        assert client.delete(f"/api/events/{event_id}", headers=headers).status_code == 204
        booking_id = booking.result()
    with client.app.state.session_factory() as session:
        event = session.get(Event, event_id)
        if booking_id:
            assert event.cancelled_at is not None
            assert session.get(Booking, booking_id).event_id == event_id
        else:
            assert event is None


@pytest.mark.parametrize("booked", [False, True])
def test_delete_rolls_back_on_commit_failure(event_api, editable_events, monkeypatch, booked):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    if booked:
        with client.app.state.session_factory() as session:
            add_booking(session, event_id)

    def fail_commit(session):
        session.flush()
        raise OperationalError("DELETE ...", {}, sqlite3.OperationalError("database is locked"))

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail_commit)
        response = client.delete(f"/api/events/{event_id}", headers=headers)
    assert response.status_code == 503
    assert response.json() == {"detail": "Database is temporarily unavailable."}
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id).cancelled_at is None
    assert client.delete(f"/api/events/{event_id}", headers=headers).status_code == 204


def test_delete_returns_safe_error_for_unexpected_failure(event_api, editable_events, monkeypatch):
    client, headers, _ = event_api
    event_id = editable_events["later"]

    def fail_commit(session):
        session.flush()
        raise RuntimeError("private database details")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with TestClient(client.app, raise_server_exceptions=False) as api:
        response = api.delete(f"/api/events/{event_id}", headers=headers)
    assert response.status_code == 500
    assert "private database details" not in response.text
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id) is not None


def test_book_tickets_preserves_price_and_allows_repeat_bookings(event_api, editable_events, buyer):
    client, admin, _ = event_api
    user_id, headers = buyer
    event_id = editable_events["same-time"]
    url = f"/api/events/{event_id}"
    first = client.post(url + "/book", headers=headers, json={"tickets": 2})
    assert first.status_code == 201
    receipt = first.json()
    assert UUID(receipt["id"]).version == 4
    assert receipt["event_id"] == event_id
    assert receipt["ticket_count"] == 2
    assert receipt["total_price_paise"] == 99900
    assert receipt["status"] == "confirmed"
    assert datetime.fromisoformat(receipt["booked_at"]).utcoffset() == timedelta(0)
    assert client.patch(url, headers=admin, json={"ticket_price_paise": 0}).status_code == 200
    second = client.post(url + "/book", headers=headers, json={"tickets": 1})
    assert second.status_code == 201
    assert second.json()["id"] != receipt["id"]
    assert second.json()["total_price_paise"] == 0
    with client.app.state.session_factory() as session:
        booking = session.get(Booking, receipt["id"])
        assert booking.user_id == user_id
        assert booking.cancelled_at is None
        assert booking.total_price_paise == 99900
        assert session.get(Event, event_id).seats_available == 0


def test_book_rejects_invalid_input_and_unauthenticated_requests(event_api, editable_events):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}/book"
    secret = client.app.state.jwt_secret
    expired = jwt.encode({"sub": "1", "exp": 1}, secret, algorithm="HS256")
    missing = jwt.encode({"sub": "999", "exp": 4102444800}, secret, algorithm="HS256")
    assert client.post(url, json={"tickets": 1}).status_code == 401
    for token in ("bad", expired, missing):
        auth = {"Authorization": f"Bearer {token}"}
        assert client.post(url, headers=auth, json={"tickets": 1}).status_code == 401
    for count in (0, -1, 1.5, "1", True, None, 2**63):
        assert client.post(url, headers=headers, json={"tickets": count}).status_code == 422
    assert client.post(url, headers=headers, json={}).status_code == 422
    for key in ("user_id", "price", "status"):
        assert client.post(url, headers=headers, json={"tickets": 1, key: 1}).status_code == 422
    for value, expected in [("invalid", 422), (uuid4(), 404)]:
        response = client.post(f"/api/events/{value}/book", headers=headers, json={"tickets": 1})
        assert response.status_code == expected
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id).seats_available == 2
        assert session.query(Booking).count() == 0


def test_book_rejects_unavailable_events_without_deducting_seats(event_api, editable_events):
    client, headers, _ = event_api
    with client.app.state.session_factory() as session:
        session.get(Event, editable_events["same-time"]).cancelled_at = datetime(2030, 1, 1, 11)
        session.commit()
    for code in ("past", "now", "sold-out", "same-time", "later"):
        url = f"/api/events/{editable_events[code]}/book"
        tickets = 3 if code == "later" else 1
        assert client.post(url, headers=headers, json={"tickets": tickets}).status_code == 409
    with client.app.state.session_factory() as session:
        assert session.query(Booking).count() == 0
        expected = {"past": 1, "now": 1, "sold-out": 0, "same-time": 3, "later": 2}
        for code, seats in expected.items():
            assert session.get(Event, editable_events[code]).seats_available == seats


@pytest.mark.parametrize("seats,tickets,successes", [(1, 1, 1), (5, 3, 1), (10, 4, 2)])
def test_concurrent_book_requests(event_api, editable_events, buyer, seats, tickets, successes):
    client, admin, _ = event_api
    event_id = editable_events["later"]
    with client.app.state.session_factory() as session:
        session.get(Event, event_id).seats_available = seats
        session.commit()
    start = Barrier(2, timeout=10)

    def book(headers):
        start.wait()
        return client.post(f"/api/events/{event_id}/book", headers=headers, json={"tickets": tickets})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(book, [admin, buyer[1]]))
    assert sorted(r.status_code for r in responses) == [201] * successes + [409] * (2 - successes)
    with client.app.state.session_factory() as session:
        assert session.query(Booking).count() == successes
        assert session.get(Event, event_id).seats_available == seats - tickets * successes


def test_book_racing_delete(event_api, editable_events, buyer):
    client, admin, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}"
    start = Barrier(2, timeout=10)

    def book():
        start.wait()
        return client.post(url + "/book", headers=buyer[1], json={"tickets": 1})

    with ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(book)
        start.wait()
        assert client.delete(url, headers=admin).status_code == 204
        response = request.result()
    with client.app.state.session_factory() as session:
        event = session.get(Event, event_id)
        if response.status_code == 201:
            assert event.cancelled_at is not None
            assert session.get(Booking, response.json()["id"]).event_id == event_id
        else:
            assert response.status_code == 404
            assert response.json()["detail"] == "Event not found."
            assert event is None
            assert session.query(Booking).count() == 0


@pytest.mark.parametrize("failure", ["insert", "commit", "overflow"])
def test_book_rolls_back_and_allows_retry(event_api, editable_events, monkeypatch, failure):
    client, headers, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}/book"

    def fail(session, *args):
        if failure == "commit":
            session.flush()
        raise OperationalError("INSERT ...", {}, sqlite3.OperationalError("database is locked"))

    with monkeypatch.context() as patch:
        if failure == "overflow":
            with client.app.state.session_factory() as session:
                session.get(Event, event_id).ticket_price_paise = 2**62
                session.commit()
        else:
            patch.setattr(Session, "add" if failure == "insert" else "commit", fail)
        response = client.post(url, headers=headers, json={"tickets": 2})
    assert response.status_code == (422 if failure == "overflow" else 503)
    assert "database is locked" not in response.text
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id).seats_available == 2
        assert session.query(Booking).count() == 0
    assert client.post(url, headers=headers, json={"tickets": 1}).status_code == 201


def test_add_seats_reopens_sold_out_event(event_api, editable_events, buyer):
    client, admin, _ = event_api
    event_id = editable_events["sold-out"]
    url = f"/api/events/{event_id}"
    response = client.post(url + "/add-seats", headers=admin, json={"seats": 5})
    assert response.status_code == 200
    assert response.json() == {"event_id": event_id, "seats_added": 5, "seats_available": 5}
    booking = client.post(url + "/book", headers=buyer[1], json={"tickets": 2})
    assert booking.status_code == 201
    assert booking.json()["total_price_paise"] == 99900
    assert client.post(url + "/add-seats", headers=admin, json={"seats": 1}).status_code == 200
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id).seats_available == 4
        saved = session.get(Booking, booking.json()["id"])
        assert (saved.ticket_count, saved.total_price_paise) == (2, 99900)


def test_add_seats_requires_admin(event_api, editable_events, buyer):
    client, _, _ = event_api
    url = f"/api/events/{editable_events['later']}/add-seats"
    secret = client.app.state.jwt_secret
    expired = jwt.encode({"sub": "1", "exp": 1}, secret, algorithm="HS256")
    missing = jwt.encode({"sub": "999", "exp": 4102444800}, secret, algorithm="HS256")
    assert client.post(url, json={"seats": 1}).status_code == 401
    for token in ("invalid", expired, missing):
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(url, headers=headers, json={"seats": 1}).status_code == 401
    assert client.post(url, headers=buyer[1], json={"seats": 1}).status_code == 403


def test_add_seats_validates_count_and_prevents_overflow(event_api, editable_events):
    client, admin, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}/add-seats"
    for count in (0, -1, 1.5, "1", True, None, 2**63, 2**63 - 1):
        assert client.post(url, headers=admin, json={"seats": count}).status_code == 422
    for body in ({}, {"seats": 2, "name": "new"}):
        assert client.post(url, headers=admin, json=body).status_code == 422
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id).seats_available == 2


def test_add_seats_rejects_inactive_and_missing_events(event_api, editable_events):
    client, admin, _ = event_api
    with client.app.state.session_factory() as session:
        session.get(Event, editable_events["later"]).cancelled_at = datetime(2030, 1, 1, 11)
        session.commit()
    deleted = editable_events["same-time"]
    assert client.delete(f"/api/events/{deleted}", headers=admin).status_code == 204
    for event_id, expected in [("bad-id", 422), (uuid4(), 404), (deleted, 404)]:
        result = client.post(f"/api/events/{event_id}/add-seats", headers=admin, json={"seats": 1})
        assert result.status_code == expected
    for code in ("past", "now", "later"):
        url = f"/api/events/{editable_events[code]}/add-seats"
        assert client.post(url, headers=admin, json={"seats": 1}).status_code == 409


@pytest.mark.parametrize("operation", ["add", "book", "patch", "delete"])
def test_add_seats_concurrent_writes(event_api, editable_events, operation):
    client, admin, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}"
    start = Barrier(2, timeout=10)

    def add():
        start.wait()
        return client.post(url + "/add-seats", headers=admin, json={"seats": 5})

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(add)
        start.wait()
        if operation == "add":
            other = client.post(url + "/add-seats", headers=admin, json={"seats": 3})
        elif operation == "book":
            other = client.post(url + "/book", headers=admin, json={"tickets": 1})
        elif operation == "patch":
            other = client.patch(url, headers=admin, json={"name": "Changed"})
        else:
            other = client.delete(url, headers=admin)
        added = pending.result()
    assert other.status_code == {"add": 200, "book": 201, "patch": 200, "delete": 204}[operation]
    with client.app.state.session_factory() as session:
        event = session.get(Event, event_id)
        if operation == "delete":
            assert added.status_code in (200, 404)
            if added.status_code == 404:
                assert added.json()["detail"] == "Event not found."
            assert event is None
            return
        assert added.status_code == 200
        assert event.seats_available == {"add": 10, "book": 6, "patch": 7}[operation]
        if operation == "patch":
            assert event.name == "Changed"


@pytest.mark.parametrize("failure", ["lock", "commit", "unexpected"])
def test_add_seats_failure_preserves_inventory(event_api, editable_events, monkeypatch, failure):
    client, admin, _ = event_api
    event_id = editable_events["later"]
    url = f"/api/events/{event_id}/add-seats"

    def fail(session):
        if failure == "unexpected":
            raise RuntimeError("private details")
        raise OperationalError("UPDATE ...", {}, sqlite3.OperationalError("database is locked"))

    with monkeypatch.context() as patch, TestClient(client.app, raise_server_exceptions=False) as api:
        patch.setattr(Session, "connection" if failure == "lock" else "commit", fail)
        response = api.post(url, headers=admin, json={"seats": 5})
    assert response.status_code == (500 if failure == "unexpected" else 503)
    assert "private details" not in response.text
    assert "database is locked" not in response.text
    with client.app.state.session_factory() as session:
        assert session.get(Event, event_id).seats_available == 2
    retry = client.post(url, headers=admin, json={"seats": 5})
    assert retry.json()["seats_available"] == 7

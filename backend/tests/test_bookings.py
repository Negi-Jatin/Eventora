import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Booking, Event


URL = "/api/bookings/me"


@pytest.fixture
def history(event_api, buyer):
    client, _, _ = event_api
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    with client.app.state.session_factory() as session:
        records = []
        for code in ("live", "past", "cancelled"):
            event = Event(
                event_code=code, name=code, venue="Tokyo", category="concert",
                starts_at=now + timedelta(days=-1 if code == "past" else 1),
                time_zone="Asia/Tokyo", seats_available=0, ticket_price_paise=800,
                cancelled_at=now if code == "cancelled" else None,
            )
            session.add(event)
            session.flush()
            for cancelled in ([False, True] if code != "past" else [False]):
                booking = Booking(
                    user_id=buyer[0], event_id=event.id, ticket_count=2,
                    total_price_paise=0 if code == "past" else 1000,
                    booked_at=now - timedelta(days=2 if code == "past" else 1),
                    status="cancelled" if cancelled else "confirmed",
                    cancelled_at=now - timedelta(hours=1) if cancelled else None,
                )
                session.add(booking)
                records.append(booking)
        session.commit()
        return records


def test_history_preserves_booking_and_event_status(event_api, buyer, history):
    client, admin, _ = event_api
    response = client.get(URL, headers=buyer[1])
    assert response.status_code == 200
    items = response.json()
    ordered = sorted(history, key=lambda row: (row.booked_at, row.id), reverse=True)
    assert [item["id"] for item in items] == [row.id for row in ordered]
    assert client.get(URL, headers=admin).json() == []
    statuses = ["confirmed", "booking_cancelled", "started", "event_cancelled", "booking_cancelled"]
    for booking, expected in zip(history, statuses, strict=True):
        item = next(i for i in items if i["id"] == booking.id)
        assert item["display_status"] == expected
        assert item["can_cancel"] == (expected == "confirmed")
        assert item["status"] == booking.status
        assert item["total_price_paise"] == booking.total_price_paise
        assert item["ticket_count"] == 2
        assert item["booked_at"].endswith("Z")
        assert (item["cancelled_at"] is None) == (booking.cancelled_at is None)
        event = item["event"]
        assert event["id"] == booking.event_id
        assert event["time_zone"] == "Asia/Tokyo"
        assert event["starts_at"].endswith("Z")
        assert (event["cancelled_at"] is not None) == (event["event_code"] == "cancelled")


def test_history_filters_before_pagination(event_api, buyer, history):
    client, _, _ = event_api
    for status, count in [("confirmed", 1), ("booking_cancelled", 2),
                          ("event_cancelled", 1), ("started", 1)]:
        response = client.get(URL, headers=buyer[1], params={"status": status})
        assert response.status_code == 200
        assert [item["display_status"] for item in response.json()] == [status] * count
    page = client.get(URL, headers=buyer[1], params={
        "status": "booking_cancelled", "offset": 1, "limit": 1,
    })
    assert [row["id"] for row in page.json()] == [min(history[1].id, history[4].id)]
    assert client.get(URL, headers=buyer[1], params={"offset": 99}).json() == []
    for params in ({"limit": 101}, {"limit": 0}, {"offset": -1}, {"status": "invalid"}):
        assert client.get(URL, headers=buyer[1], params=params).status_code == 422


def test_history_requires_authenticated_owner(event_api, buyer, history):
    client, admin, _ = event_api
    assert client.get(URL).status_code == 401
    expired = jwt.encode({"sub": "1", "exp": 1}, client.app.state.jwt_secret, algorithm="HS256")
    for token in ("invalid", expired):
        assert client.get(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 401
    result = client.get(URL, headers=admin, params={"user_id": buyer[0]})
    assert result.status_code == 200
    assert result.json() == []


@pytest.mark.parametrize("action", ["event_cancel", "user_cancel", "reschedule", "book"])
def test_history_during_concurrent_write(event_api, buyer, history, action):
    client, admin, _ = event_api
    event_id = history[0].event_id
    url = f"/api/events/{event_id}"
    if action == "book":
        assert client.post(url + "/add-seats", headers=admin, json={"seats": 1}).status_code == 200
    start = Barrier(2, timeout=10)

    def write():
        start.wait()
        if action == "event_cancel":
            assert client.delete(url, headers=admin).status_code == 204
        elif action == "reschedule":
            later = (history[0].booked_at + timedelta(days=5)).replace(tzinfo=timezone.utc)
            assert client.patch(url, headers=admin, json={
                "starts_at": later.isoformat(), "time_zone": "UTC", "venue": "London",
            }).status_code == 200
        elif action == "book":
            assert client.post(url + "/book", headers=buyer[1], json={"tickets": 1}).status_code == 201
        else:
            assert client.post(cancel_url(history[0].id), headers=buyer[1]).status_code == 200

    def read():
        response = client.get(URL, headers=buyer[1])
        assert response.status_code == 200
        return response.json()

    before = read()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(write)
        start.wait()
        during = read()
        pending.result()
    after = read()
    assert before != after
    assert during in (before, after)
    item = next(row for row in after if row["id"] == history[0].id)
    if action == "reschedule":
        assert item["event"]["venue"] == "London"
        assert item["event"]["time_zone"] == "UTC"
    elif action == "book":
        assert len(after) == 6
    else:
        assert item["can_cancel"] is False
        assert item["display_status"] == ("event_cancelled" if action == "event_cancel" else "booking_cancelled")


@pytest.mark.parametrize("status", [503, 500])
def test_history_safe_runtime_errors(event_api, monkeypatch, status):
    client, admin, _ = event_api

    def fail(*args, **kwargs):
        if status == 503:
            raise OperationalError("SELECT ...", {}, sqlite3.OperationalError("private details"))
        raise RuntimeError("private details")

    with monkeypatch.context() as patch, TestClient(client.app, raise_server_exceptions=False) as api:
        patch.setattr(Session, "execute", fail)
        response = api.get(URL, headers=admin)
    assert response.status_code == status
    assert "private details" not in response.text
    assert client.get(URL, headers=admin).status_code == 200


def cancel_url(booking_id):
    return f"/api/bookings/{booking_id}/cancel"


def test_cancel_restores_sold_out_seats_once_and_keeps_original_total(event_api, buyer, history):
    client, admin, _ = event_api
    booking = history[0]
    url = cancel_url(booking.id)
    response = client.post(url, headers=buyer[1])
    assert response.status_code == 200
    receipt = response.json()
    assert receipt == {
        "id": booking.id, "event_id": booking.event_id, "status": "cancelled",
        "ticket_count": 2, "seats_restored": 2, "total_price_paise": 1000,
        "cancelled_at": receipt["cancelled_at"],
    }
    assert datetime.fromisoformat(receipt["cancelled_at"]).utcoffset() == timedelta(0)
    assert client.post(url, headers=buyer[1]).status_code == 409
    for path in ("/api/events", "/api/events/search?name=live"):
        events = client.get(path, headers=buyer[1]).json()
        assert next(e for e in events if e["id"] == booking.event_id)["seats_available"] == 2
    rows = client.get(URL, headers=buyer[1]).json()
    item = next(row for row in rows if row["id"] == booking.id)
    assert item["display_status"] == "booking_cancelled"
    assert item["cancelled_at"] == receipt["cancelled_at"]
    assert item["can_cancel"] is False
    event_url = f"/api/events/{booking.event_id}"
    assert client.post(event_url + "/book", headers=admin, json={"tickets": 2}).status_code == 201
    assert client.delete(event_url, headers=admin).status_code == 204
    with client.app.state.session_factory() as session:
        assert session.get(Event, booking.event_id).cancelled_at is not None


def test_cancel_requires_owner_and_rejects_partial_requests(event_api, buyer, history):
    client, admin, _ = event_api
    url = cancel_url(history[0].id)
    assert client.post(url).status_code == 401
    secret = client.app.state.jwt_secret
    expired = jwt.encode({"sub": str(buyer[0]), "exp": 1}, secret, algorithm="HS256")
    missing = jwt.encode({"sub": "999", "exp": 4102444800}, secret, algorithm="HS256")
    for token in ("bad", expired, missing):
        assert client.post(url, headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.post(cancel_url("bad"), headers=admin).status_code == 422
    assert client.post(cancel_url(uuid4()), headers=admin).status_code == 404
    assert client.post(url, headers=admin).status_code == 404
    assert client.post(url, headers=buyer[1], json={"tickets": 1}).status_code == 422
    with client.app.state.session_factory() as session:
        assert session.get(Booking, history[0].id).status == "confirmed"
        assert session.get(Event, history[0].event_id).seats_available == 0


def test_cancel_blocks_inactive_bookings_and_overflow(event_api, buyer, history):
    client, _, _ = event_api
    for booking in history[1:]:
        assert client.post(cancel_url(booking.id), headers=buyer[1]).status_code == 409
    with client.app.state.session_factory() as session:
        assert all(event.seats_available == 0 for event in session.query(Event))
        session.get(Event, history[0].event_id).seats_available = 2**63 - 1
        session.commit()
    assert client.post(cancel_url(history[0].id), headers=buyer[1]).status_code == 409
    with client.app.state.session_factory() as session:
        assert session.get(Booking, history[0].id).status == "confirmed"
        assert session.get(Event, history[0].event_id).seats_available == 2**63 - 1


def test_cancel_rejects_exact_event_start(event_api, buyer, history, monkeypatch):
    from app import bookings

    client, _, _ = event_api
    with client.app.state.session_factory() as session:
        start = session.get(Event, history[0].event_id).starts_at.replace(tzinfo=timezone.utc)

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return start.astimezone(tz)

    monkeypatch.setattr(bookings, "datetime", FrozenDatetime)
    assert client.post(cancel_url(history[0].id), headers=buyer[1]).status_code == 409


@pytest.mark.parametrize("operation", ["repeat", "other", "add", "book", "delete", "patch"])
def test_cancel_concurrent_operations(event_api, buyer, history, operation):
    client, admin, _ = event_api
    booking = history[0]
    url = cancel_url(booking.id)
    event_url = f"/api/events/{booking.event_id}"
    assert client.post(event_url + "/add-seats", headers=admin, json={"seats": 4}).status_code == 200
    if operation == "other":
        assert client.patch(event_url, headers=admin, json={"ticket_price_paise": 0}).status_code == 200
        second = client.post(event_url + "/book", headers=admin, json={"tickets": 1}).json()
        assert client.post(cancel_url(second["id"]), headers=buyer[1]).status_code == 404
    start = Barrier(2, timeout=10)

    def cancel():
        start.wait()
        return client.post(url, headers=buyer[1])

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(cancel)
        start.wait()
        if operation == "repeat":
            other = client.post(url, headers=buyer[1])
        elif operation == "other":
            other = client.post(cancel_url(second["id"]), headers=admin)
        elif operation == "book":
            other = client.post(event_url + "/book", headers=admin, json={"tickets": 3})
        elif operation == "add":
            other = client.post(event_url + "/add-seats", headers=admin, json={"seats": 5})
        elif operation == "patch":
            later = history[0].booked_at + timedelta(days=6)
            other = client.patch(event_url, headers=admin, json={
                "time_zone": "UTC", "starts_at": later.isoformat() + "Z",
            })
        else:
            other = client.delete(event_url, headers=admin)
        result = pending.result()
    if operation == "repeat":
        assert sorted([result.status_code, other.status_code]) == [200, 409]
    elif operation == "delete":
        assert other.status_code == 204
        assert result.status_code in (200, 409)
    else:
        assert result.status_code == 200
        assert other.status_code == (201 if operation == "book" else 200)
    with client.app.state.session_factory() as session:
        event = session.get(Event, booking.event_id)
        saved = session.get(Booking, booking.id)
        if operation == "delete":
            assert event.cancelled_at is not None
        if operation == "delete" and result.status_code == 409:
            assert saved.status == "confirmed"
            assert event.seats_available == 4
        else:
            assert saved.status == "cancelled"
            assert event.seats_available == {"add": 11, "book": 3}.get(operation, 6)


@pytest.mark.parametrize("failure", ["lock", "update", "restore", "commit", "unexpected"])
def test_cancel_failure_rolls_back_and_allows_retry(event_api, buyer, history, monkeypatch, failure):
    client, _, _ = event_api
    booking = history[0]
    url = cancel_url(booking.id)
    original_execute = Session.execute

    def fail(*args, **kwargs):
        if failure == "unexpected":
            raise RuntimeError("private details")
        raise OperationalError("UPDATE ...", {}, sqlite3.OperationalError("database is locked"))

    def execute(session, statement, *args, **kwargs):
        target = "events" if failure == "restore" else "bookings"
        if statement.is_update and statement.table.name == target:
            fail()
        return original_execute(session, statement, *args, **kwargs)

    with monkeypatch.context() as patch, TestClient(client.app, raise_server_exceptions=False) as api:
        if failure in ("update", "restore"):
            patch.setattr(Session, "execute", execute)
        else:
            patch.setattr(Session, "connection" if failure == "lock" else "commit", fail)
        response = api.post(url, headers=buyer[1])
    assert response.status_code == (500 if failure == "unexpected" else 503)
    assert "private details" not in response.text
    assert "database is locked" not in response.text
    with client.app.state.session_factory() as session:
        saved = session.get(Booking, booking.id)
        assert saved.status == "confirmed" and saved.cancelled_at is None
        assert session.get(Event, booking.event_id).seats_available == 0
    assert client.post(url, headers=buyer[1]).status_code == 200

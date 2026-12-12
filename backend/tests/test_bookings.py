import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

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
            with client.app.state.session_factory() as session:
                booking = session.get(Booking, history[0].id)
                booking.status = "cancelled"
                booking.cancelled_at = datetime.now(timezone.utc).replace(tzinfo=None)
                session.commit()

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

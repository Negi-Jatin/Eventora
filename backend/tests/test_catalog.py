from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from threading import Barrier
from uuid import uuid4
import sqlite3

import pytest
from PIL import Image
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Event


PUBLIC = "/api/public/events"


@pytest.fixture
def catalog(event_api, tmp_path, monkeypatch):
    client, admin, _ = event_api
    folder = tmp_path / "posters"
    monkeypatch.setenv("EVENT_POSTER_DIR", str(folder))
    details = dict(
        event_code="SHOW", name="Jazz", venue="London", category="Music",
        time_zone="UTC", starts_at=(datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
        seats_available=1, ticket_price_paise=500,
    )
    created = client.post("/api/events", headers=admin, json=details)
    assert created.status_code == 201
    return client, admin, "/api/events/" + created.json()["id"], details, folder


def image_bytes(fmt="PNG", size=(60, 80)):
    data = BytesIO()
    Image.new("RGB", size, "green").save(data, format=fmt)
    return data.getvalue()


def upload(client, admin, url, filename="event.png", data=None):
    content = image_bytes() if data is None else data
    return client.post(url + "/poster", headers=admin, files={"poster": (filename, content)})


def test_description_contract(catalog):
    client, admin, url, details, _ = catalog
    details.update(event_code="TWO", description="  Night\nTwo  ")
    created = client.post("/api/events", headers=admin, json=details)
    assert created.status_code == 201
    assert created.json()["description"] == "Night\nTwo"
    details.pop("seats_available")
    details["event_code"] = "SHOW"
    assert client.put(url, headers=admin, json=details).json()["description"] == "Night\nTwo"
    assert client.patch(url, headers=admin, json={"name": "Live"}).json()["description"] == "Night\nTwo"
    for value in (None, "   "):
        assert client.patch(url, headers=admin, json={"description": value}).json()["description"] is None
    for bad in ({"description": "x" * 3001}, {"poster_url": "/someone-else.jpg"}):
        assert client.patch(url, headers=admin, json=bad).status_code == 422


def test_public_catalog_and_protected_actions(catalog):
    client, admin, url, _, _ = catalog
    detail = "/api/public" + url.removeprefix("/api")
    item = client.get(detail).json()
    assert item["name"] == "Jazz"
    assert set(item) == {"id", "name", "venue", "event_code", "category", "description",
                         "poster_url", "starts_at", "time_zone", "seats_available", "ticket_price_paise"}
    assert client.get(PUBLIC).json() == [item]
    assert client.get(PUBLIC + "/search?name=jaz&limit=1").json() == [item]
    assert client.get(PUBLIC + "/search?offset=1").json() == []
    assert client.get(PUBLIC + "/search?min_price_paise=-1").status_code == 422
    assert client.get(PUBLIC + "/bad").status_code == 422
    assert client.get("/api/events").status_code == 401
    assert client.get("/api/events/search").status_code == 401
    assert client.post(url + "/book", json={"tickets": 1}).status_code == 401
    assert client.post(url + "/book", headers=admin, json={"tickets": 1}).status_code == 201
    assert client.get(detail).json()["seats_available"] == 0
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get(detail).status_code == 404
    assert client.get(PUBLIC).json() == client.get(PUBLIC + "/search").json() == []


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_poster_lifecycle(catalog, fmt):
    client, admin, url, _, folder = catalog
    result = upload(client, admin, url, "poster." + fmt.lower(), image_bytes(fmt))
    assert result.status_code == 200
    poster = result.json()["poster_url"]
    assert client.get(poster).headers["content-type"] == "image/webp"
    assert client.get(PUBLIC).json()[0]["poster_url"] == poster
    assert client.get("/api/events/search", headers=admin).json()[0]["poster_url"] == poster
    new = upload(client, admin, url).json()["poster_url"]
    assert new != poster and client.get(poster).status_code == 404
    assert client.delete(url + "/poster", headers=admin).status_code == 204
    assert client.get(new).status_code == 404
    assert client.get(PUBLIC).json()[0]["poster_url"] is None
    assert upload(client, admin, url).status_code == 200
    assert client.delete(url, headers=admin).status_code == 204
    assert not list(folder.iterdir())


def test_cancelled_event_keeps_booking_poster(catalog, buyer):
    client, admin, url, _, _ = catalog
    poster = upload(client, admin, url).json()["poster_url"]
    assert client.post(url + "/book", headers=buyer[1], json={"tickets": 1}).status_code == 201
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get("/api/bookings/me", headers=buyer[1]).json()[0]["event"]["poster_url"] == poster
    assert client.get(poster).status_code == 200
    assert upload(client, admin, url).status_code == 409
    assert client.delete(url + "/poster", headers=admin).status_code == 409


def test_upload_validations(catalog, buyer):
    client, admin, url, _, _ = catalog
    assert upload(client, {}, url).status_code == 401
    assert upload(client, buyer[1], url).status_code == 403
    assert client.delete(url + "/poster", headers=buyer[1]).status_code == 403
    assert upload(client, admin, "/api/events/" + str(uuid4())).status_code == 404
    assert client.post(url + "/poster", headers=admin).status_code == 422
    for filename, data, expected in [
        ("empty.png", b"", 422), ("broken.jpg", b"broken", 422),
        ("wrong.jpg", image_bytes(), 415), ("test.gif", image_bytes("GIF"), 415),
        ("huge.png", b"x" * (5 * 1024**2 + 1), 413),
        ("wide.png", image_bytes(size=(9000, 1)), 422),
    ]:
        assert upload(client, admin, url, filename, data).status_code == expected
    with client.app.state.session_factory() as session:
        session.get(Event, url.split("/")[-1]).starts_at = datetime(2000, 1, 1)
        session.commit()
    assert upload(client, admin, url).status_code == 409
    assert client.get(PUBLIC).json() == []
    assert client.get(PUBLIC + "/" + url.split("/")[-1]).status_code == 404


def test_poster_rollback_and_storage_failure(catalog, monkeypatch):
    client, admin, url, _, folder = catalog
    original = upload(client, admin, url).json()["poster_url"]
    assert upload(client, admin, url, data=b"corrupt").status_code == 422

    def fail(*args, **kwargs):
        raise OperationalError("UPDATE", {}, sqlite3.OperationalError("locked"))

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail)
        assert upload(client, admin, url).status_code == 503
        assert client.delete(url + "/poster", headers=admin).status_code == 503
    assert len(list(folder.iterdir())) == 1
    with monkeypatch.context() as patch:
        patch.setenv("EVENT_POSTER_DIR", str(next(folder.iterdir())))
        assert upload(client, admin, url).status_code == 503
    assert client.get(original).status_code == 200
    assert client.get(PUBLIC).json()[0]["poster_url"] == original
    next(folder.iterdir()).unlink()
    assert client.get(original).status_code == 404


def test_guest_database_outage_returns_safe_error(catalog, monkeypatch):
    client, _, url, _, _ = catalog

    def unavailable(*args, **kwargs):
        raise OperationalError("SELECT", {}, sqlite3.OperationalError("private details"))

    monkeypatch.setattr(Session, "scalars", unavailable)
    monkeypatch.setattr(Session, "scalar", unavailable)
    for path in (PUBLIC, PUBLIC + "/search", PUBLIC + "/" + url.split("/")[-1]):
        response = client.get(path)
        assert response.status_code == 503
        assert "private details" not in response.text


@pytest.mark.parametrize("action", ["upload", "delete", "patch", "cancel"])
def test_concurrent_poster_changes(catalog, action):
    client, admin, url, _, folder = catalog
    assert upload(client, admin, url).status_code == 200
    if action == "cancel":
        assert client.post(url + "/book", headers=admin, json={"tickets": 1}).status_code == 201
    start = Barrier(2, timeout=10)

    def replace():
        start.wait()
        return upload(client, admin, url)

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(replace)
        start.wait()
        if action == "upload":
            assert upload(client, admin, url).status_code == 200
        elif action == "patch":
            assert client.patch(url, headers=admin, json={"name": "Changed"}).status_code == 200
        else:
            assert client.delete(url, headers=admin).status_code == 204
        result = pending.result()
    if action == "delete":
        assert result.status_code in (200, 404)
        assert not list(folder.iterdir())
        return
    assert result.status_code in ((200, 409) if action == "cancel" else (200,))
    with client.app.state.session_factory() as session:
        event = session.get(Event, url.split("/")[-1])
        assert [path.name for path in folder.iterdir()] == [event.poster_url.split("/")[-1]]
        assert client.get(event.poster_url).status_code == 200
        if action == "patch":
            assert event.name == "Changed"

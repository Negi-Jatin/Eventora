from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.main import create_app


@pytest.fixture
def migrated_session(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOKING_DATABASE_URL", f"sqlite:///{tmp_path / 'upgrade.sqlite3'}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0002")
    app = create_app()
    with TestClient(app), app.state.session_factory() as session:
        session.execute(text("INSERT INTO users (email, password_hash, role) "
                             "VALUES ('sam@example.com', 'test', 'user')"))
        event_id = str(uuid4())
        session.execute(text("""
            INSERT INTO events (id, event_code, name, venue, category, starts_at,
                                time_zone, ticket_price_paise, seats_available)
            VALUES (:id, 'LIVE', 'Music', 'Tokyo', 'concert', '2030-01-01 10:00:00',
                    'Asia/Tokyo', 500, 7)
        """), {"id": event_id})
        session.commit()
        command.upgrade(config, "head")
        yield session, event_id


def test_upgrade_preserves_event_and_protects_booking_history(migrated_session):
    session, event_id = migrated_session
    assert session.execute(text("SELECT id, seats_available, cancelled_at FROM events")).one() == (
        event_id, 7, None
    )
    from app.models import Booking

    booking = Booking(user_id=1, event_id=event_id, ticket_count=3, total_price_paise=1500)
    session.add(booking)
    session.commit()
    assert UUID(booking.id).version == 4
    assert booking.booked_at is not None
    assert booking.status == "confirmed"
    assert booking.cancelled_at is None
    for statement in ("DELETE FROM events", "DELETE FROM users"):
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            session.execute(text(statement))
        session.rollback()


@pytest.mark.parametrize("count,total,status", [
    (0, 0, "confirmed"), (1.5, 750, "confirmed"), (1, -1, "confirmed"),
    (1, 5.5, "confirmed"), (1, 500, "invalid"),
])
def test_invalid_booking_is_rejected(migrated_session, count, total, status):
    session, event_id = migrated_session
    with pytest.raises(IntegrityError, match="CHECK"):
        session.execute(text("""
            INSERT INTO bookings (id, user_id, event_id, ticket_count, total_price_paise,
                                  booked_at, status)
            VALUES (:id, 1, :event_id, :count, :total, CURRENT_TIMESTAMP, :status)
        """), dict(id=str(uuid4()), event_id=event_id, count=count, total=total, status=status))


@pytest.mark.parametrize("change", [
    "status = 'cancelled'",
    "cancelled_at = CURRENT_TIMESTAMP",
])
def test_booking_status_and_timestamp_must_change_together(migrated_session, change):
    session, event_id = migrated_session
    session.execute(text("""
        INSERT INTO bookings (id, user_id, event_id, ticket_count, total_price_paise)
        VALUES (:id, 1, :event_id, 1, 500)
    """), {"id": str(uuid4()), "event_id": event_id})
    session.commit()
    with pytest.raises(IntegrityError, match="ck_bookings_cancellation"):
        session.execute(text(f"UPDATE bookings SET {change}"))
    session.rollback()
    session.execute(text("""
        UPDATE bookings SET status = 'cancelled', cancelled_at = CURRENT_TIMESTAMP
    """))
    session.commit()
    assert session.scalar(text("SELECT cancelled_at FROM bookings")) is not None

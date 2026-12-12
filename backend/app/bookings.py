from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AfterValidator, BaseModel, ConfigDict
from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.auth.tokens import require_user
from app.database import get_session
from app.events import SQLITE_MAX_INTEGER, EventPagination, storage_time
from app.models import Booking, Event, User

router = APIRouter(prefix="/api/bookings", tags=["bookings"])
DisplayStatus = Literal["confirmed", "booking_cancelled", "event_cancelled", "started"]


def restore_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc)


StoredTimestamp = Annotated[datetime, AfterValidator(restore_utc)]


class HistoryFilters(EventPagination):
    status: DisplayStatus | None = None


class BookedEvent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_code: str
    poster_url: str | None
    name: str
    venue: str
    category: str
    starts_at: StoredTimestamp
    time_zone: str
    cancelled_at: StoredTimestamp | None


class BookingHistoryItem(BaseModel):
    id: UUID
    ticket_count: int
    total_price_paise: int
    booked_at: StoredTimestamp
    status: Literal["confirmed", "cancelled"]
    cancelled_at: StoredTimestamp | None
    display_status: DisplayStatus
    can_cancel: bool
    event: BookedEvent


@router.get("/me")
def my_bookings(
    filters: Annotated[HistoryFilters, Query()],
    user: Annotated[User, Depends(require_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[BookingHistoryItem]:
    now = storage_time(datetime.now(timezone.utc))
    display_status = case(
        (Booking.status == "cancelled", "booking_cancelled"),
        (Event.cancelled_at.is_not(None), "event_cancelled"),
        (Event.starts_at <= now, "started"),
        else_="confirmed",
    )
    query = (
        select(Booking, Event, display_status)
        .join(Event, Booking.event_id == Event.id)
        .where(Booking.user_id == user.id)
        .order_by(Booking.booked_at.desc(), Booking.id.desc())
    )
    if filters.status is not None:
        query = query.where(display_status == filters.status)
    rows = session.execute(query.limit(filters.limit).offset(filters.offset))
    return [
        BookingHistoryItem(
            id=booking.id,
            ticket_count=booking.ticket_count,
            total_price_paise=booking.total_price_paise,
            booked_at=booking.booked_at,
            status=booking.status,
            cancelled_at=booking.cancelled_at,
            display_status=state,
            can_cancel=state == "confirmed",
            event=event,
        )
        for booking, event, state in rows
    ]


class FullCancellation(BaseModel):
    """Reject partial requests instead of silently cancelling every ticket."""

    model_config = ConfigDict(extra="forbid")


class CancellationReceipt(BaseModel):
    id: UUID
    event_id: UUID
    ticket_count: int
    total_price_paise: int
    status: Literal["cancelled"] = "cancelled"
    cancelled_at: StoredTimestamp
    seats_restored: int


@router.post("/{booking_id}/cancel")
def cancel_booking(
    booking_id: UUID,
    user: Annotated[User, Depends(require_user)],
    session: Annotated[Session, Depends(get_session)],
    request: FullCancellation | None = None,
) -> CancellationReceipt:
    # Serialize with booking, event cancellation and rescheduling before reading the clock.
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    now = storage_time(datetime.now(timezone.utc))
    owned = (Booking.id == str(booking_id), Booking.user_id == user.id)
    cancel = (
        update(Booking)
        .where(*owned, Booking.status == "confirmed")
        .values(status="cancelled", cancelled_at=now)
        .returning(Booking.event_id, Booking.ticket_count, Booking.total_price_paise)
    )
    booking = session.execute(cancel).one_or_none()
    if booking is None:
        if session.scalar(select(Booking.id).where(*owned)) is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        raise HTTPException(status_code=409, detail="Booking already cancelled.")

    restore = (
        update(Event)
        .where(
            Event.id == booking.event_id,
            Event.cancelled_at.is_(None),
            Event.starts_at > now,
            Event.seats_available <= SQLITE_MAX_INTEGER - booking.ticket_count,
        )
        .values(seats_available=Event.seats_available + booking.ticket_count)
        .returning(Event.id)
    )
    if session.execute(restore).one_or_none() is None:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Event has started, was cancelled, or cannot accept the restored seats.",
        )

    receipt = CancellationReceipt(
        id=booking_id,
        event_id=booking.event_id,
        ticket_count=booking.ticket_count,
        total_price_paise=booking.total_price_paise,
        cancelled_at=now,
        seats_restored=booking.ticket_count,
    )
    session.commit()
    return receipt

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from logging import getLogger
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import (
    AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator,
)
from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.auth.tokens import require_admin, require_user
from app.database import get_session
from app.models import Booking, Event, User

router = APIRouter(prefix="/api/events", tags=["events"])
public_router = APIRouter(prefix="/api/public/events", tags=["public events"])
logger = getLogger(__name__)
SQLITE_MAX_INTEGER = 2**63 - 1
EventCode = Annotated[str, Field(min_length=1, max_length=64)]
EventLabel = Annotated[str, Field(min_length=1, max_length=200)]
EventCategory = Annotated[str, Field(min_length=1, max_length=80)]
Description = Annotated[str, Field(max_length=3000), AfterValidator(lambda text: text or None)]
VenueTimeZone = Annotated[str, Field(min_length=1, max_length=100)]
TicketPrice = Annotated[int, Field(strict=True, ge=0, le=SQLITE_MAX_INTEGER)]


def require_future_start(value: datetime) -> datetime:
    if value <= datetime.now(timezone.utc):
        raise ValueError("Event start time must be in the future.")
    return value


def venue_timezone(value: str) -> ZoneInfo:
    try:
        return ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError("Use an IANA time zone such as Asia/Tokyo.") from error


def validate_start_offset(start: datetime, zone: ZoneInfo) -> None:
    try:
        zone_offset = start.astimezone(timezone.utc).astimezone(zone).utcoffset()
    except OverflowError as error:
        raise ValueError("Date-time is outside the supported UTC range.") from error
    if zone_offset != start.utcoffset():
        raise ValueError("Start time offset must match the venue time zone on that date.")


def storage_time(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class EventDetails(BaseModel):
    description: Description | None = None
    event_code: EventCode
    name: EventLabel
    venue: EventLabel
    category: EventCategory
    ticket_price_paise: TicketPrice
    starts_at: datetime
    time_zone: VenueTimeZone


class EventReplacement(EventDetails):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    starts_at: AwareDatetime

    @field_validator("starts_at")
    @classmethod
    def validate_start(cls, value: datetime) -> datetime:
        return require_future_start(value)

    @field_validator("time_zone")
    @classmethod
    def validate_venue_time_zone(cls, value: str, info: ValidationInfo) -> str:
        zone = venue_timezone(value)
        start = info.data.get("starts_at")
        if start is not None:
            validate_start_offset(start, zone)
        return value


class EventCreate(EventReplacement):
    seats_available: int = Field(strict=True, ge=1, le=SQLITE_MAX_INTEGER)


class EventPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_code: EventCode | None = None
    description: Description | None = None
    name: EventLabel | None = None
    venue: EventLabel | None = None
    category: EventCategory | None = None
    ticket_price_paise: TicketPrice | None = None
    starts_at: AwareDatetime | None = None
    time_zone: VenueTimeZone | None = None

    @field_validator("*", mode="before")
    @classmethod
    def reject_null(cls, value: object, info: ValidationInfo) -> object:
        if value is None and info.field_name != "description":
            raise ValueError("Omit this field to keep its current value.")
        return value

    @field_validator("starts_at")
    @classmethod
    def validate_start(cls, value: datetime) -> datetime:
        return require_future_start(value)

    @field_validator("time_zone")
    @classmethod
    def validate_venue_time_zone(cls, value: str) -> str:
        venue_timezone(value)
        return value

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Provide at least one event field to update.")
        return self


class EventResponse(EventDetails):
    model_config = ConfigDict(from_attributes=True)

    id: str
    poster_url: str | None
    seats_available: int

    @field_validator("starts_at")
    @classmethod
    def restore_utc_offset(cls, value: datetime) -> datetime:
        # SQLite's DateTime column stores our normalized UTC timestamps without an offset.
        return value.replace(tzinfo=timezone.utc)


class EventPagination(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=SQLITE_MAX_INTEGER)


class EventPage(BaseModel):
    items: list[EventResponse]
    total: int
    limit: int
    offset: int
    has_more: bool
    categories: list[str]


class EventSearch(EventPagination):
    q: str | None = Field(default=None, max_length=200)
    available_only: bool = False
    sort: Literal["earliest", "price_asc", "price_desc"] = "earliest"
    include_meta: bool = False
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    venue: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    starts_from: AwareDatetime | None = None
    starts_before: AwareDatetime | None = None
    min_price_paise: int | None = Field(default=None, ge=0, le=SQLITE_MAX_INTEGER)
    max_price_paise: int | None = Field(default=None, ge=0, le=SQLITE_MAX_INTEGER)

    @field_validator("starts_from", "starts_before", mode="before")
    @classmethod
    def parse_date_time(cls, value: str | None) -> datetime | None:
        if value is None:
            return None
        return datetime.fromisoformat(value)

    @field_validator("starts_from", "starts_before")
    @classmethod
    def normalize_date_time(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        try:
            return value.astimezone(timezone.utc)
        except OverflowError as error:
            raise ValueError("Date-time is outside the supported UTC range.") from error

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        if self.starts_from is not None and self.starts_before is not None:
            if self.starts_from >= self.starts_before:
                raise ValueError("starts_from must be earlier than starts_before.")
        if self.min_price_paise is not None and self.max_price_paise is not None:
            if self.min_price_paise > self.max_price_paise:
                raise ValueError("min_price_paise must be less than or equal to max_price_paise.")
        return self


def upcoming_events_query() -> Select[tuple[Event]]:
    now_utc = storage_time(datetime.now(timezone.utc))
    return (
        select(Event)
        .where(Event.starts_at > now_utc, Event.cancelled_at.is_(None))
        .order_by(Event.starts_at, Event.id)
    )


def fetch_event_page(
    session: Session, query: Select[tuple[Event]], pagination: EventPagination
) -> Sequence[Event]:
    try:
        return session.scalars(query.limit(pagination.limit).offset(pagination.offset)).all()
    except OperationalError as error:
        logger.warning("Could not read events from the database: %s", type(error.orig).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Events are temporarily unavailable.",
        ) from error


@public_router.get("", response_model=list[EventResponse])
@router.get("", response_model=list[EventResponse], dependencies=[Depends(require_user)])
def list_upcoming_events(
    pagination: Annotated[EventPagination, Query()],
    session: Annotated[Session, Depends(get_session)],
) -> Sequence[Event]:
    return fetch_event_page(session, upcoming_events_query(), pagination)


@public_router.get("/search", response_model=list[EventResponse] | EventPage)
@router.get("/search", response_model=list[EventResponse] | EventPage, dependencies=[Depends(require_user)])
def search_events(
    filters: Annotated[EventSearch, Query()],
    session: Annotated[Session, Depends(get_session)],
) -> Sequence[Event] | EventPage:
    upcoming = upcoming_events_query()
    query = upcoming
    if filters.q:
        query = query.where(or_(*(
            func.unicode_casefold(column).contains(filters.q.casefold(), autoescape=True)
            for column in (Event.name, Event.venue, Event.category)
        )))
    if filters.available_only:
        query = query.where(Event.seats_available > 0)
    if filters.sort != "earliest":
        price = Event.ticket_price_paise
        order = price.asc() if filters.sort == "price_asc" else price.desc()
        query = query.order_by(None).order_by(order, Event.starts_at, Event.id)
    if filters.name is not None:
        query = query.where(func.unicode_casefold(Event.name).contains(
            filters.name.casefold(), autoescape=True
        ))
    if filters.venue is not None:
        query = query.where(func.unicode_casefold(Event.venue).contains(
            filters.venue.casefold(), autoescape=True
        ))
    if filters.category is not None:
        query = query.where(func.unicode_casefold(Event.category) == filters.category.casefold())
    if filters.starts_from is not None:
        query = query.where(Event.starts_at >= filters.starts_from.replace(tzinfo=None))
    if filters.starts_before is not None:
        query = query.where(Event.starts_at < filters.starts_before.replace(tzinfo=None))
    if filters.min_price_paise is not None:
        query = query.where(Event.ticket_price_paise >= filters.min_price_paise)
    if filters.max_price_paise is not None:
        query = query.where(Event.ticket_price_paise <= filters.max_price_paise)
    if not filters.include_meta:
        return fetch_event_page(session, query, filters)

    page = EventPagination(limit=filters.limit or 12, offset=filters.offset)
    items = fetch_event_page(session, query, page)
    total = session.scalar(query.order_by(None).with_only_columns(func.count(Event.id)))
    # Categories come from all upcoming events, independent of the current page and filters.
    categories = session.scalars(
        upcoming.order_by(None).with_only_columns(func.min(Event.category))
        .group_by(func.unicode_casefold(Event.category)).order_by(func.unicode_casefold(Event.category))
    ).all()
    return EventPage(items=items, total=total, limit=page.limit, offset=page.offset,
                     has_more=page.offset + len(items) < total, categories=categories)


@public_router.get("/{event_id}", response_model=EventResponse)
def public_event(event_id: UUID, session: Annotated[Session, Depends(get_session)]) -> Event:
    event = session.scalar(upcoming_events_query().where(Event.id == str(event_id)))
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found.")
    return event


@contextmanager
def write_event(session: Session) -> Iterator[None]:
    try:
        yield
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if getattr(error.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="This event code already exists."
            ) from error
        raise


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=EventResponse,
    dependencies=[Depends(require_admin)],
)
def create_event(
    details: EventCreate, session: Annotated[Session, Depends(get_session)]
) -> Event:
    event = Event(**details.model_dump(exclude={"starts_at"}), starts_at=storage_time(details.starts_at))
    with write_event(session):
        session.add(event)
    return event


@router.put("/{event_id}", response_model=EventResponse, dependencies=[Depends(require_admin)])
def replace_event(
    event_id: UUID, details: EventReplacement, session: Annotated[Session, Depends(get_session)]
) -> Event:
    return apply_event_update(event_id, details, session)


@router.patch("/{event_id}", response_model=EventResponse, dependencies=[Depends(require_admin)])
def update_event(
    event_id: UUID, details: EventPatch, session: Annotated[Session, Depends(get_session)]
) -> Event:
    return apply_event_update(event_id, details, session)


def apply_event_update(event_id: UUID, details: EventReplacement | EventPatch, session: Session) -> Event:
    event = session.get(Event, str(event_id))
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    if event.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cancelled events cannot be edited."
        )
    if event.starts_at <= storage_time(datetime.now(timezone.utc)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Started events cannot be edited."
        )

    changes = details.model_dump(exclude_unset=isinstance(details, EventPatch))
    if details.starts_at is not None:
        zone = venue_timezone(details.time_zone or event.time_zone)
        try:
            validate_start_offset(details.starts_at, zone)
            changes["starts_at"] = storage_time(details.starts_at)
        except (ValueError, OverflowError) as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=[{"loc": ["body", "starts_at"], "msg": str(error), "type": "value_error"}],
            ) from error

    query = update(Event).where(
        Event.id == event.id,
        Event.cancelled_at.is_(None),
        Event.starts_at > storage_time(datetime.now(timezone.utc)),
    )
    if "starts_at" in changes or "time_zone" in changes:
        # Reject a concurrent schedule edit so the validated start and zone stay consistent.
        query = query.where(Event.starts_at == event.starts_at, Event.time_zone == event.time_zone)

    with write_event(session):
        edited = session.scalars(
            query.values(**changes).returning(Event),
            execution_options={"populate_existing": True},
        ).one_or_none()
        if edited is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Event changed or has already started. Refresh and try again.",
            )
    return edited


def check_inventory_event(session: Session, event_id: UUID, now: datetime) -> None:
    event = session.get(Event, str(event_id))
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found.")
    if event.cancelled_at is not None:
        raise HTTPException(status_code=409, detail="Event has been cancelled.")
    if event.starts_at <= storage_time(now):
        raise HTTPException(status_code=409, detail="Event has already started.")


class AddSeatsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seats: int = Field(strict=True, ge=1, le=SQLITE_MAX_INTEGER)


class SeatAddition(BaseModel):
    event_id: UUID
    seats_added: int
    seats_available: int


@router.post("/{event_id}/add-seats", dependencies=[Depends(require_admin)])
def add_seats(
    event_id: UUID,
    request: AddSeatsRequest,
    session: Annotated[Session, Depends(get_session)],
) -> SeatAddition:
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    now = datetime.now(timezone.utc)
    increase = (
        update(Event)
        .where(
            Event.id == str(event_id),
            Event.cancelled_at.is_(None),
            Event.starts_at > storage_time(now),
            Event.seats_available <= SQLITE_MAX_INTEGER - request.seats,
        )
        .values(seats_available=Event.seats_available + request.seats)
        .returning(Event.seats_available)
    )
    available = session.scalar(increase)
    if available is None:
        check_inventory_event(session, event_id, now)
        raise HTTPException(status_code=422, detail="Seat count exceeds the supported limit.")
    session.commit()
    return SeatAddition(event_id=event_id, seats_added=request.seats, seats_available=available)


class TicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tickets: int = Field(strict=True, ge=1, le=SQLITE_MAX_INTEGER)
    expected_price_paise: int | None = Field(default=None, strict=True, ge=0, le=SQLITE_MAX_INTEGER)


class BookingReceipt(BaseModel):
    id: UUID
    event_id: UUID
    ticket_count: int
    total_price_paise: int
    status: str
    booked_at: AwareDatetime


@router.post("/{event_id}/book", status_code=status.HTTP_201_CREATED)
def book_tickets(
    event_id: UUID,
    request: TicketRequest,
    user: Annotated[User, Depends(require_user)],
    session: Annotated[Session, Depends(get_session)],
) -> BookingReceipt:
    # Check the clock after waiting for any pending price, seat or cancellation write.
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    now = datetime.now(timezone.utc)
    reserve = (
        update(Event)
        .where(
            Event.id == str(event_id),
            Event.cancelled_at.is_(None),
            Event.starts_at > storage_time(now),
            Event.seats_available >= request.tickets,
        )
        .values(seats_available=Event.seats_available - request.tickets)
        .returning(Event.ticket_price_paise)
    )
    price = session.scalar(reserve)
    if price is None:
        check_inventory_event(session, event_id, now)
        raise HTTPException(status_code=409, detail="Not enough seats available.")

    if request.expected_price_paise is not None and request.expected_price_paise != price:
        session.rollback()
        raise HTTPException(status_code=409, detail="Price changed. Review the new total before confirming.")
    total = price * request.tickets
    if total > SQLITE_MAX_INTEGER:
        raise HTTPException(status_code=422, detail="Booking total exceeds the supported amount.")
    booking = Booking(
        user_id=user.id,
        event_id=str(event_id),
        ticket_count=request.tickets,
        total_price_paise=total,
        booked_at=storage_time(now),
    )
    session.add(booking)
    session.flush()
    receipt = BookingReceipt(
        id=booking.id,
        event_id=event_id,
        ticket_count=booking.ticket_count,
        total_price_paise=total,
        status=booking.status,
        booked_at=now,
    )
    session.commit()
    return receipt


@router.delete(
    "/{event_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)]
)
def delete_event(event_id: UUID, session: Annotated[Session, Depends(get_session)]) -> None:
    # Reserve the SQLite writer before checking history so a booking cannot
    # appear between the history check and permanent deletion.
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    event = session.get(Event, str(event_id))
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    if event.cancelled_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Event already cancelled.")
    now = storage_time(datetime.now(timezone.utc))
    if event.starts_at <= now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Started events cannot be deleted."
        )

    history = select(Booking.id).where(Booking.event_id == event.id)
    has_history = session.scalar(select(history.exists()))
    if has_history:
        event.cancelled_at = now
    else:
        session.delete(event)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if getattr(error.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Event has related records."
            ) from error
        raise

import sqlite3
from collections.abc import Sequence
from datetime import datetime, timezone
from logging import getLogger
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator,
)
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.auth.tokens import require_admin, require_user
from app.database import get_session
from app.models import Event

router = APIRouter(prefix="/api/events", tags=["events"])
logger = getLogger(__name__)
SQLITE_MAX_INTEGER = 2**63 - 1


class EventDetails(BaseModel):
    event_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    venue: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=80)
    ticket_price_paise: int = Field(strict=True, ge=0, le=SQLITE_MAX_INTEGER)
    starts_at: datetime
    time_zone: str = Field(min_length=1, max_length=100)


class EventCreate(EventDetails):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    starts_at: AwareDatetime
    seats_available: int = Field(strict=True, ge=1, le=SQLITE_MAX_INTEGER)

    @field_validator("starts_at")
    @classmethod
    def require_future_start(cls, value: datetime) -> datetime:
        if value <= datetime.now(timezone.utc):
            raise ValueError("Event start time must be in the future.")
        return value

    @field_validator("time_zone")
    @classmethod
    def validate_venue_time_zone(cls, value: str, info: ValidationInfo) -> str:
        try:
            venue_zone = ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("Use an IANA time zone such as Asia/Tokyo.") from error
        start = info.data.get("starts_at")
        if start is not None and start.astimezone(venue_zone).utcoffset() != start.utcoffset():
            raise ValueError("Start time offset must match the venue time zone on that date.")
        return value


class EventResponse(EventDetails):
    model_config = ConfigDict(from_attributes=True)

    id: str
    seats_available: int

    @field_validator("starts_at")
    @classmethod
    def restore_utc_offset(cls, value: datetime) -> datetime:
        # SQLite's DateTime column stores our normalized UTC timestamps without an offset.
        return value.replace(tzinfo=timezone.utc)


class EventPagination(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=SQLITE_MAX_INTEGER)


class EventSearch(EventPagination):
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
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    return select(Event).where(Event.starts_at > now_utc).order_by(Event.starts_at, Event.id)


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


@router.get("", response_model=list[EventResponse], dependencies=[Depends(require_user)])
def list_upcoming_events(
    pagination: Annotated[EventPagination, Query()],
    session: Annotated[Session, Depends(get_session)],
) -> Sequence[Event]:
    return fetch_event_page(session, upcoming_events_query(), pagination)


@router.get("/search", response_model=list[EventResponse], dependencies=[Depends(require_user)])
def search_events(
    filters: Annotated[EventSearch, Query()],
    session: Annotated[Session, Depends(get_session)],
) -> Sequence[Event]:
    query = upcoming_events_query()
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
    return fetch_event_page(session, query, filters)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=EventResponse,
    dependencies=[Depends(require_admin)],
)
def create_event(
    details: EventCreate, session: Annotated[Session, Depends(get_session)]
) -> Event:
    starts_at_utc = details.starts_at.astimezone(timezone.utc).replace(tzinfo=None)
    event = Event(**details.model_dump(exclude={"starts_at"}), starts_at=starts_at_utc)
    session.add(event)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if getattr(error.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="This event code already exists."
            ) from error
        raise
    return event

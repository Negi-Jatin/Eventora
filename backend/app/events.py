import sqlite3
from datetime import datetime, timezone
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.tokens import require_admin, require_user
from app.database import get_session
from app.models import Event

router = APIRouter(prefix="/api/events", tags=["events"])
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


def upcoming_events_query() -> Select[tuple[Event]]:
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    return select(Event).where(Event.starts_at > now_utc).order_by(Event.starts_at, Event.id)


@router.get("", response_model=list[EventResponse], dependencies=[Depends(require_user)])
def list_upcoming_events(
    pagination: Annotated[EventPagination, Query()],
    session: Annotated[Session, Depends(get_session)],
) -> list[Event]:
    query = upcoming_events_query().limit(pagination.limit).offset(pagination.offset)
    return list(session.scalars(query))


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

import os
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session


def database_url() -> str:
    return os.getenv("BOOKING_DATABASE_URL", "sqlite:///./booking.sqlite3")


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session

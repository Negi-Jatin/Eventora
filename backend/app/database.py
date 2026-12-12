import os
from collections.abc import Iterator
from sqlite3 import Connection

from fastapi import Request
from sqlalchemy.pool import ConnectionPoolEntry
from sqlalchemy.orm import Session


def database_url() -> str:
    return os.getenv("BOOKING_DATABASE_URL", "sqlite:///./booking.sqlite3")


def register_sqlite_functions(connection: Connection, _: ConnectionPoolEntry) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.create_function("unicode_casefold", 1, str.casefold, deterministic=True)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session

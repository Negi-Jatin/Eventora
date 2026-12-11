# Event Ticket Booking System

A ticket booking system for the Incubyte TDD kata. The backend uses FastAPI.
The planned frontend uses React and Tailwind.

## Backend setup

Install Python 3.12 or later and [uv](https://docs.astral.sh/uv/), then run:

```sh
cd backend
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked pytest
uv run --locked uvicorn app.main:app
```

Open http://127.0.0.1:8000/docs for the API documentation.

The API stores data in `backend/booking.sqlite3` by default. Set
`BOOKING_DATABASE_URL` before running migrations and starting the API to use
a different SQLite file.

Public registration is available at `POST /api/auth/register`. It accepts an
email and a password of 8 to 128 characters. Public registration creates a
regular user. Emails are stored in lowercase and must be unique.

## My AI Usage

OpenAI Codex helped discuss the architecture and set up the FastAPI project and
pytest runner. It drafted the registration tests before implementing the route,
SQLite migration, and password hashing. It then helped separate the HTTP route
from the registration service while keeping the same API tests. This section
will track further use and include my own reflection before submission.
Original assessment conversations belong in `prompts/`.

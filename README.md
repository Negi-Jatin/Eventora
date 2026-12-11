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

Log in at `POST /api/auth/login` with the same email and password. A successful
login returns `access_token` and `token_type` (`bearer`). Send the token as
`Authorization: Bearer <access_token>` to protected routes. Tokens expire after
one hour. Set `BOOKING_JWT_SECRET` to a strong random secret of at least 32 bytes
to keep tokens valid across server restarts. Local runs use a temporary key when
the variable is unset.

After running the migration, create an admin from the backend directory with
`uv run --locked python -m app.create_admin admin@example.com`. The command
prompts for a password. Admins use the same login endpoint.

## My AI Usage

I used OpenAI Codex to discuss the backend architecture, the registration API
contract, and how to break the work into TDD steps. Codex also helped implement
the registration flow and handled routine setup for FastAPI, pytest, and Alembic.

Original assessment conversations belong in `prompts/`.

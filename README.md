# Event Ticket Booking System

A ticket booking system for the Incubyte TDD kata. The backend uses FastAPI.
The planned frontend uses React and Tailwind.

## Backend setup

Install Python 3.12 or later and [uv](https://docs.astral.sh/uv/), then run:

```sh
cd backend
uv sync --locked
uv run --locked pytest
uv run --locked uvicorn app.main:app
```

Open http://127.0.0.1:8000/docs for the API documentation.

## My AI Usage

OpenAI Codex helped discuss the architecture and set up the FastAPI project and
pytest runner. This section will track further use and include my own reflection
before submission. Original assessment conversations belong in `prompts/`.

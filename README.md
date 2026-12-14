# Eventora

Discover events, book tickets and manage reservations. Browse as a guest and sign in when you're ready to book.

**React · Vite · Tailwind CSS · FastAPI · SQLAlchemy · SQLite**

[Features](#features) · [Run locally](#run-locally)

![Eventora homepage with featured events and category filters](docs/screenshots/home.jpg)

## Features

- **Find an event.** Search by name, venue or category. Filter by date, price and availability, then check the venue's local start time and remaining seats.
- **Book tickets.** Choose a quantity and review the total. If the price changes before confirmation, Eventora asks you to confirm again. A database transaction prevents two people from booking the same last seat.
- **Manage bookings.** View upcoming, past and cancelled bookings. Cancel a full reservation before the event starts to release the seats, or book again at the current price.
- **Organise events.** Admins can publish events, upload posters, edit details and add seats. Cancelling an event removes it from search and preserves booking history for attendees.

<details>
<summary>See event details, checkout, booking history and the admin dashboard</summary>

| Event details | Ticket selection |
| --- | --- |
| ![Event time, location and remaining seats](docs/screenshots/details.jpg) | ![Booking dialog with quantity and total](docs/screenshots/booking.jpg) |

| My Bookings | Admin dashboard |
| --- | --- |
| ![Booking history and cancellation controls](docs/screenshots/tickets.jpg) | ![Admin inventory, event filters and actions](docs/screenshots/admin.jpg) |

</details>

## Run locally

Install Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node.js 22. Start both terminals in the project root.

**Terminal 1 · API with 16 sample events and posters**

```sh
cd backend
uv sync --locked
uv run --locked python -m app.demo
```

**Terminal 2 · Web app**

```sh
cd frontend
npm ci
npm run dev
```

Open [Eventora](http://localhost:5173) or explore the [interactive API docs](http://127.0.0.1:8000/docs).

<details>
<summary>Try the admin dashboard</summary>

With the demo running, open a new PowerShell terminal in the project root.

```powershell
cd backend
$env:BOOKING_DATABASE_URL = "sqlite:///./eventora-demo.sqlite3"
uv run --locked python -m app.create_admin admin@example.com
```

Choose a password when prompted. Sign in with that account and open the [admin dashboard](http://localhost:5173/admin).

</details>

<details>
<summary>Start with an empty database</summary>

Stop the demo API and run these commands in a fresh terminal from the project root. The default database is `backend/booking.sqlite3`.

```sh
cd backend
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn app.main:app
```

</details>

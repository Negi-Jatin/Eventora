# Eventora — Event Ticket Booking System

Guests can search upcoming events by name, venue or category and filter by
date, price and availability. Sign in to reserve tickets, see booking history
or cancel before an event starts. Admins manage events, posters and inventory
from a separate dashboard.

The React frontend uses Vite and Tailwind. The FastAPI backend uses SQLAlchemy
and SQLite. Prices are stored as integer paise and event times are stored in UTC.

[Test report](docs/test-report.md) · [My AI Usage](#my-ai-usage) · [Conversation records](prompts/)

![Homepage with featured events, category filters and posters](docs/screenshots/home.jpg)

| Event details | Ticket selection |
| --- | --- |
| ![Event time, location and remaining seats](docs/screenshots/details.jpg) | ![Booking dialog with quantity and total](docs/screenshots/booking.jpg) |

| My Bookings | Admin dashboard |
| --- | --- |
| ![Booking history and cancellation controls](docs/screenshots/tickets.jpg) | ![Admin inventory, event filters and actions](docs/screenshots/admin.jpg) |

## Run the demo

Install Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node.js 22.

```sh
cd backend
uv sync --locked
uv run --locked python -m app.demo
```

The demo includes 16 sample events and their posters. It starts
the API on port 8000 and uses `eventora-demo.sqlite3`. To use your own events,
start the regular backend described below instead.

In a second terminal with Node.js 22 installed, run:

```sh
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. The development server proxies API and poster requests
to port 8000. The homepage requests 12 matching events at a time. It converts
the viewer's local calendar dates to UTC for the search API. Run `npm test` for catalog checks and
`npm run build` for the production bundle. For a separate production API,
set `VITE_API_ORIGIN` before building and configure the allowed frontend origin.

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

The API allows browser requests from `http://localhost:5173` and
`http://127.0.0.1:5173` by default. To replace these defaults, set
`CORS_ORIGINS` before starting the backend. Use comma-separated origins
including the scheme and any non-default port, without paths or trailing
slashes. For example, in PowerShell:

```powershell
$env:CORS_ORIGINS = "https://tickets.example.com,https://admin.example.com"
```

The API stores data in `backend/booking.sqlite3` by default. Set
`BOOKING_DATABASE_URL` before running migrations and starting the API to use
a different SQLite file.

Public registration is available at `POST /api/auth/register`. It accepts an
email and a password of 8 to 128 characters. Public registration creates a
regular user. Emails are stored in lowercase and must be unique.

Log in at `POST /api/auth/login` with the same email and password. A successful
login returns `access_token`, `token_type` (`bearer`) and `role` (`user` or `admin`).
Eventora uses the role for dashboard navigation. The server checks the account
role in the database for every admin operation. Send the token as
`Authorization: Bearer <access_token>` to protected routes. Tokens expire after
one hour. Set `BOOKING_JWT_SECRET` to a strong random secret of at least 32 bytes
to keep tokens valid across server restarts. Local runs use a temporary key when
the variable is unset.

After running the migration, create an admin from the backend directory with
`uv run --locked python -m app.create_admin admin@example.com`. The command
prompts for a password. Admins use the same login endpoint.

For the isolated demo, set `$env:BOOKING_DATABASE_URL = "sqlite:///./eventora-demo.sqlite3"`
in the PowerShell terminal used to create the admin. Open `/admin` or choose
**Admin dashboard** in the account menu. The dashboard shows upcoming events,
with 10 per page. Use the event menu to edit details, add seats, change the
poster or remove the event. Event times use the selected venue time zone.
If the poster upload fails after saving an event, retry just the poster.

Admins can create events at `POST /api/events` with a bearer token. Send
`event_code`, `name`, `venue`, `category`, a future `starts_at` with its
UTC offset, the venue's IANA `time_zone`, `ticket_price_paise`, and
`seats_available`. For example, `2027-07-20T19:00:00-04:00` matches
`America/New_York` on that date. The API returns a UUID and the start time in UTC.

Any signed-in user can call `GET /api/events` with a bearer token. It returns
uncancelled events that start strictly after the current time, earliest first, with ID
breaking ties. Sold-out events still appear with zero available seats. An empty
result is `[]`.

Use `GET /api/events?limit=20&offset=0` to page through results. `limit` is
optional and accepts 1 to 100. `offset` skips results in that sorted order and
defaults to 0. With neither parameter, the API returns all upcoming events.

Use `GET /api/events/search?venue=Pune&category=concert&max_price_paise=50000`
to filter the upcoming list. Name and venue match part of the text, and
category matches the full value. Text matching ignores case. Combine filters
with `limit` and `offset` to page through the matches.

Both search routes accept `q` for partial matches across name, venue or category.
Use `available_only=true` to hide sold-out events and `sort=price_asc` or
`sort=price_desc` for price order. The default is `earliest`.
With `include_meta=true`, the response contains `items`, `total`, `limit`,
`offset`, `has_more` and categories from all upcoming events. Otherwise it
remains a list. Changes between page requests can shift offsets. Refresh to
retrieve the latest ordering.

`starts_from` is inclusive and `starts_before` is exclusive. Both require a
date and time with a UTC offset. Price bounds `min_price_paise` and
`max_price_paise` are inclusive and can be equal. With no filters, search
returns the same results as the upcoming list. Invalid filters return `422`.
A database read failure returns `503` with `Events are temporarily unavailable.`

Admins can replace all seven editable fields of an upcoming event with
`PUT /api/events/{id}`, as required by the assessment. Omitting any editable
field returns `422`. The dashboard uses `PATCH /api/events/{id}`
for partial edits so the admin can send
only changed fields, such as `{"venue": "New venue"}`, instead of resending the
full event. The editable fields are `event_code`, `name`, `venue`, `category`,
`starts_at`, `time_zone`, and `ticket_price_paise`. Seat inventory is outside
this edit operation.

A new `starts_at` must be in the future, and its offset must match the venue
time zone. Editing just `time_zone` keeps the same UTC start time. An event
that has already started returns `409`, including when the requested edit
tries to reschedule it. Cancelled events also return `409`, even if cancellation
commits between the initial read and the update. Sending `cancelled_at` in a
PUT or PATCH request returns `422`. If the database cannot complete the edit, the API
returns `503`.

### Delete or cancel an event

Admins can call `DELETE /api/events/{id}` before the event starts. A successful
request returns `204` with an empty body. An event with no booking history is
deleted permanently, freeing its code. If any booking exists, even a cancelled
one, the API records the UTC cancellation time and retains the event code,
seat count and booking history. Both outcomes remove the event from lists and search.

Missing events return `404`. Started or already cancelled events return `409`.
SQLite reserves the write transaction before checking booking history so
concurrent writes cannot change that decision mid-request.

### Book tickets

Signed-in users and admins can send `{"tickets": 3}` to
`POST /api/events/{id}/book`. Each successful request creates a separate
booking and returns `201` with a booking UUID, event ID, ticket count, total
in paise, status and UTC booking time. The server uses the signed-in account
and the event price at reservation time. Later price edits leave this total intact.
The booking popup sends the displayed unit price as `expected_price_paise`.
If the price changes before reservation, the API returns `409` without
deducting seats. The popup refreshes the total and asks for confirmation
again. Clients that omit this optional field accept the current price.

The database checks availability and deducts seats in one conditional update.
The deduction and booking insert commit together. A missing event returns
`404`. Started or cancelled events and insufficient seats return `409`.
Ticket counts must be positive whole numbers. Invalid input returns `422`.

### Add seats

Admins can send `{"seats": 50}` to `POST /api/events/{id}/add-seats` to add
50 seats to the current availability, including when an event is sold out.
The API returns `200` with `event_id`, `seats_added`, and `seats_available`.
Each successful request adds seats again. The database increments availability
atomically so a simultaneous booking or another addition is counted too.

Missing events return `404`. Started or cancelled events return `409`.
The API returns `422` for invalid counts, extra fields, or integer overflow.
Seat counts must be positive whole numbers.

### View my bookings

Open `/my-bookings` from the account menu or booking confirmation. The page
shows six bookings per batch, with tabs for all, upcoming, past, user-cancelled
and event-cancelled bookings. Each card represents a separate booking.
Book again opens a new booking at the current price if seats are available.

`GET /api/bookings/me` returns the signed-in user's bookings, newest first.
Each entry includes the original booking total and current event details.
The booking's `cancelled_at` records user cancellation. The nested
`event.cancelled_at` records admin cancellation. Both timestamps use UTC.

Use `GET /api/bookings/me?status=event_cancelled&limit=10&offset=0` to filter
before pagination. The filter matches `display_status`, evaluated in this order:

1. `booking_cancelled` when the user cancelled, even if the admin later cancelled the event.
2. `event_cancelled` when the admin cancelled an event with a confirmed booking.
3. `started` once the event's start time is reached.
4. `confirmed` for all other bookings. Only these entries have `can_cancel` set to true.

### Cancel a booking

Send `POST /api/bookings/{id}/cancel` with a bearer token and no request body.
Only the owner can cancel a confirmed booking before the event starts. The
API restores all tickets and records the UTC cancellation time in one transaction.
The `200` response includes `seats_restored`, the original ticket count and
total, the booking and event IDs, the status and cancellation time.

An unknown booking or another user's booking returns `404`. Repeat cancellations,
started events and cancelled events return `409`. A request specifying a partial
ticket count returns `422`. The booking remains visible in My Bookings.

## Guest browsing and event posters

Guests can use `GET /api/public/events`, `GET /api/public/events/search` and
`GET /api/public/events/{id}` without signing in. List and search share the
protected endpoints' filters and pagination. Sold-out events stay visible.
Past, cancelled and missing events return `404` on the public detail route.
Booking still requires a bearer token. After login, refresh the event details
before confirming the ticket count and price.

Event creation and replacement accept an optional plain-text `description`
of up to 3,000 characters. PUT clears an omitted description. PATCH keeps it
when omitted and clears it on null or blank input. Render descriptions as text.

Admins can upload or replace a poster with `POST /api/events/{id}/poster`
using the multipart field `poster`. An upload failure leaves the event saved
so the admin can retry. Use `DELETE /api/events/{id}/poster` to remove it.
Both operations require an active upcoming event.

Upload a still JPEG, PNG or WebP up to 5 MiB, 20 megapixels and 8,192 pixels
per side. A 900 × 1200 portrait works well. The backend stores a WebP up to
1200 × 1600 with the original aspect ratio. Resolve `poster_url` against the
API origin and show a fallback if it is null or the image cannot be loaded.
The URL is public. Event cancellation keeps the image for My Bookings.
Each event has at most one WebP BLOB in `event_posters`. The API serves it at
`GET /api/public/events/{id}/poster`. Use the returned versioned URL to pick
up replacements. Uploads update the image and URL in one transaction.
PUT and PATCH preserve the poster. Explicit poster removal or permanent
event deletion removes its BLOB. Database backups now include uploaded images.

Migration 0006 imports legacy uploads from `backend/uploads/events/` or
`EVENT_POSTER_DIR`. Make those files available before upgrading. The migration
leaves originals in place and stops if a referenced file is missing.
The isolated demo imports the two sheets in `backend/demo_assets/` into
individual poster records. Restarting the demo preserves admin edits and removals.

## Future enhancements

**PDF tickets** would let users download a copy of a confirmed booking.

**Partial cancellation** would let a user return selected tickets from a
multi-ticket booking while keeping the remaining tickets confirmed. Only the
returned seats would become available again.

**Notify Me** would let users subscribe to a sold-out event. When an admin
adds seats or a customer cancels a booking, subscribers would receive an alert
if availability rises from zero. An alert would leave seats open for booking.

## My AI Usage

I used OpenAI Codex to discuss the backend architecture and review each API
contract before coding. During auth review, I asked how public signup blocks
admin access, how JWT secrets are stored, and how the API handles duplicate
accounts and unique IDs.

I set the event creation rules for future start times, worldwide venues, and
at least one seat. I agreed to store prices in paise and approved keeping
sold-out events in the upcoming list. I also asked for a query design that can
support search, filters, and pagination.

I chose guest browsing, sign-in at booking, a dedicated event page and a
booking dialog. I also asked for separate cancellation states so customers
can tell whether they cancelled a ticket or the organiser cancelled the event.

I used ChatGPT and OpenAI Codex for design discussions, boilerplate and
implementation. Codex translated the rules into validation code, API handlers,
database changes and React components. I used AI assistance for mockups and
sample artwork, writing tests, checking browser flows and preparing documentation.

### Reflection

Discussing one endpoint at a time helped me spot questions I had missed.
For example, what happens if an admin changes the price while a customer
is booking? We added a price check so the customer can review the new
total before committing. Asking for failing tests first also gave me a way
to check the generated changes against the rules I had chosen. Browser
testing exposed a gap that API tests alone could miss, described in the
[test report](docs/test-report.md).

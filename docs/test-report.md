# Eventora test report

13 December 2026 · Application revision `96a787b` · Windows · Node.js 22.16.0

| Check | Working directory | Command | Result |
| --- | --- | --- | --- |
| Backend | `backend/` | `uv run --locked pytest -q --tb=short` | 164 passed in 76.59 seconds |
| Frontend | `frontend/` | `npm test` | 26 passed, 0 failed, 0 skipped |
| Production build | `frontend/` | `npm run build` | Passed |

All 190 automated tests passed. The backend run used the project's existing
virtual environment. The commands above reproduce the checks after README setup.
The frontend count covers JavaScript logic. Browser checks are separate.

## Integration checks

The API review covered registration and login, event creation, list, search,
replacement and deletion, booking, adding seats, personal history and cancellation.
Backend tests also exercise concurrent inventory changes and database failures.

In an isolated browser review, an admin created a 10-seat event and added
5 seats. Booking two tickets at ₹199.99 each produced a ₹399.98 total and
13 remaining seats. Cancelling restored availability to 15. After rebooking
and admin cancellation, the history distinguished the two cancellation reasons.

For the screenshots, Chrome loaded the production build against a temporary
SQLite database seeded with 16 events. The home page, event details, booking
dialog, booking history and dashboard rendered successfully.

## Known limitation

If the homepage stays open past an event's start time, its Book button can
remain enabled until refresh. The server rejects bookings after the start
time. Refreshing removes the expired listing.

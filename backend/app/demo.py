"""Start Eventora with a separate, persistent local sample database."""

import os
from io import BytesIO
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import uvicorn
from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from app.models import Event
from app.posters import store_poster


def main():
    url = "sqlite:///./eventora-demo.sqlite3"
    os.environ["BOOKING_DATABASE_URL"] = url
    engine = create_engine(url)
    first_import = not inspect(engine).has_table("event_posters")
    command.upgrade(Config("alembic.ini"), "head")
    with Session(engine) as session:
        seed_events(session, first_import=first_import)
        session.commit()
    engine.dispose()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


def seed_events(session, *, first_import=False):
    shows = [
        ("BLOOM", "Midnight Bloom", "Music", "Mumbai", 1299, 19, "An intimate evening of indie soul and live vocals under the stars."),
        ("SCRIPT", "Off Script", "Comedy", "Bengaluru", 799, 20, "A stand-up set built around audience stories and improvised punchlines."),
        ("RUN", "City Run", "Sports", "Delhi", 499, 6, "Join a sunrise community run through the city. Choose your pace and meet at the starting line."),
        ("CLAY", "Clay Club", "Workshops", "Pune", 1499, 11, "Learn to throw your first bowl on a pottery wheel. Materials and firing are included."),
        ("ECHOES", "Echoes Live", "Music", "Pune", 1899, 19, "A night of live guitars, indie anthems and acoustic encores."),
        ("STAGE", "The Last Letter", "Theatre", "Mumbai", 650, 18, "An original play about two friends and a letter that arrived twenty years late."),
        ("TECH", "Design Systems Meetup", "Tech", "Hyderabad", 0, 15, "Meet designers and engineers building accessible tools for the web."),
        ("PRINT", "Print Studio", "Workshops", "Jaipur", 900, 10, "Explore the craft of block printing with local artisans."),
        ("JAZZ", "Rooftop Jazz", "Music", "Kolkata", 850, 19, "A sunset set of jazz standards with a local brass quartet."),
        ("RALLY", "Morning Smash", "Sports", "Chennai", 350, 8, "Bring your racket for a friendly doubles badminton tournament."),
        ("LAUGH", "Chai & Punchlines", "Comedy", "Delhi", 499, 18, "Three comics share stories over cutting chai."),
        ("LIGHT", "Light & Shadow", "Theatre", "Kochi", 600, 19, "Watch coastal folklore come alive through shadow puppetry."),
        ("WEB", "Creative Coding", "Tech", "Bengaluru", 0, 14, "Bring a laptop and make generative art in your browser."),
        ("WALK", "Street Photo Walk", "Workshops", "Mumbai", 450, 7, "Capture the morning markets with a local photographer."),
        ("BASS", "After Hours", "Music", "Goa", 1599, 21, "An open-air electronic set by the sea."),
        ("IMPROV", "Yes, And…", "Comedy", "Pune", 550, 20, "Suggest a scene and see the improv troupe build a show around it."),
    ]
    existing = {event.event_code: event for event in session.scalars(
        select(Event).where(Event.event_code.like("DEMO-%"))
    )}
    pending = {}
    today = datetime.now(ZoneInfo("Asia/Kolkata"))
    for index, (code, name, category, venue, price, hour, description) in enumerate(shows):
        previous = existing.get(f"DEMO-{code}")
        if previous:
            if first_import and previous.poster_url is None:
                pending[index] = previous
            continue
        start = (today + timedelta(days=6 + 2 * index)).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        event = Event(
            event_code=f"DEMO-{code}", name=name, category=category, venue=venue,
            starts_at=start.astimezone(timezone.utc).replace(tzinfo=None),
            time_zone="Asia/Kolkata", ticket_price_paise=price * 100,
            seats_available=0 if code == "STAGE" else 60, description=description,
        )
        session.add(event)
        pending[index] = event

    session.flush()
    # The two demo sheets follow the catalog order, one portrait per grid cell.
    assets = Path(__file__).resolve().parents[1] / "demo_assets"
    for filename, offset, columns, rows in [("posters.png", 0, 2, 2), ("shows.png", 4, 4, 3)]:
        with Image.open(assets / filename) as sheet:
            for index in range(columns * rows):
                if index + offset not in pending:
                    continue
                row, column = divmod(index, columns)
                w, h = sheet.width / columns, sheet.height / rows
                tile = sheet.crop((column*w + 2, row*h + 2, (column+1)*w - 2, (row+1)*h - 2))
                output = BytesIO()
                tile.save(output, format="WEBP", quality=90)
                store_poster(session, pending[index + offset], output.getvalue())


if __name__ == "__main__":
    main()

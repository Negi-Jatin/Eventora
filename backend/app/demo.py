"""Start Eventora with a separate, persistent local sample database."""

import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Event


def main():
    url = "sqlite:///./eventora-demo.sqlite3"
    os.environ["BOOKING_DATABASE_URL"] = url
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url)
    with Session(engine) as session:
        seed_events(session)
        session.commit()
    engine.dispose()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


def seed_events(session):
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
    existing = set(session.scalars(select(Event.event_code).where(Event.event_code.like("DEMO-%"))))
    today = datetime.now(ZoneInfo("Asia/Kolkata"))
    for index, (code, name, category, venue, price, hour, description) in enumerate(shows):
        if f"DEMO-{code}" in existing:
            continue
        start = (today + timedelta(days=6 + 2 * index)).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        session.add(Event(
            event_code=f"DEMO-{code}", name=name, category=category, venue=venue,
            starts_at=start.astimezone(timezone.utc).replace(tzinfo=None),
            time_zone="Asia/Kolkata", ticket_price_paise=price * 100,
            seats_available=0 if code == "STAGE" else 60, description=description,
        ))


if __name__ == "__main__":
    main()

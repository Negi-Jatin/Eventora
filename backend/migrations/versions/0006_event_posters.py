"""Move uploaded WebP files into the event database."""

import os
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def folder():
    default = Path(__file__).resolve().parents[2] / "uploads/events"
    return Path(os.getenv("EVENT_POSTER_DIR", default))


def upgrade():
    db = op.get_bind()
    prefix = "/uploads/events/"
    uploads = db.execute(sa.text(
        "SELECT id, poster_url FROM events WHERE poster_url LIKE '/uploads/events/%'"
    )).all()
    # Validate legacy paths before creating the table. Leave original files intact.
    files = {}
    for event_id, url in uploads:
        name = url.removeprefix(prefix)
        if name != f"{UUID(name.removesuffix('.webp'))}.webp":
            raise ValueError("Unexpected legacy poster filename")
        path = folder() / name
        if not path.is_file():
            raise FileNotFoundError(path)
        files[event_id] = path

    posters = op.create_table(
        "event_posters",
        sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("image_data", sa.LargeBinary(), nullable=False),
    )
    for event_id, path in files.items():
        db.execute(posters.insert().values(event_id=event_id, image_data=path.read_bytes()))
        db.execute(sa.text("UPDATE events SET poster_url=:url WHERE id=:id"), {
            "id": event_id, "url": f"/api/public/events/{event_id}/poster?v={uuid4()}"
        })


def downgrade():
    db = op.get_bind()
    for event_id, data in db.execute(sa.text("SELECT event_id, image_data FROM event_posters")):
        folder().mkdir(parents=True, exist_ok=True)
        name = f"{uuid4()}.webp"
        (folder() / name).write_bytes(data)
        db.execute(sa.text("UPDATE events SET poster_url=:url WHERE id=:id"),
                   {"url": "/uploads/events/" + name, "id": event_id})
    op.drop_table("event_posters")

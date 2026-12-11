"""Create events with ticket price in paise and start time in UTC."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("event_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("venue", sa.String(200), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("time_zone", sa.String(100), nullable=False),
        sa.Column("ticket_price_paise", sa.Integer(), nullable=False),
        sa.Column("seats_available", sa.Integer(), nullable=False),
        sa.UniqueConstraint("event_code", name="uq_events_event_code"),
        sa.CheckConstraint("ticket_price_paise >= 0", name="ck_events_price"),
        sa.CheckConstraint("seats_available >= 0", name="ck_events_seats"),
    )


def downgrade() -> None:
    op.drop_table("events")

"""Store booking history and separate event and booking cancellations."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("cancelled_at", sa.DateTime(), nullable=True))
    op.create_table(
        "bookings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id"), nullable=False),
        sa.Column("ticket_count", sa.Integer(), nullable=False),
        sa.Column("total_price_paise", sa.Integer(), nullable=False),
        sa.Column("booked_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("status", sa.String(10), nullable=False, server_default="confirmed"),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("typeof(ticket_count) = 'integer' AND ticket_count >= 1",
                           name="ck_bookings_count"),
        sa.CheckConstraint("typeof(total_price_paise) = 'integer' AND total_price_paise >= 0",
                           name="ck_bookings_total"),
        sa.CheckConstraint("status IN ('confirmed', 'cancelled')", name="ck_bookings_status"),
    )
    op.create_index("ix_bookings_user_id", "bookings", ["user_id"])
    op.create_index("ix_bookings_event_id", "bookings", ["event_id"])


def downgrade() -> None:
    op.drop_table("bookings")
    op.drop_column("events", "cancelled_at")

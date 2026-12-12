"""Keep booking status and cancellation time consistent."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

consistent = (
    "(status = 'confirmed' AND cancelled_at IS NULL) OR "
    "(status = 'cancelled' AND cancelled_at IS NOT NULL)"
)


def upgrade() -> None:
    if op.get_bind().scalar(sa.text(f"SELECT 1 FROM bookings WHERE NOT ({consistent}) LIMIT 1")):
        raise RuntimeError("Resolve inconsistent booking cancellation records before upgrading.")
    with op.batch_alter_table("bookings") as batch:
        batch.create_check_constraint("ck_bookings_cancellation", consistent)


def downgrade() -> None:
    with op.batch_alter_table("bookings") as batch:
        batch.drop_constraint("ck_bookings_cancellation", type_="check")

"""Add optional event descriptions and poster references."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("poster_url", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("events", "poster_url")
    op.drop_column("events", "description")

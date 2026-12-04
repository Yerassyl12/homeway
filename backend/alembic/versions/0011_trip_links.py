"""Ссылка персоналу: случайный токен у постоянного номера рейса

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trip_links",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.String(43), nullable=False),
        sa.Column("shift_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("run_id", name=op.f("pk_trip_links")),
        sa.UniqueConstraint("token", name=op.f("uq_trip_links_token")),
    )
    op.create_index(
        op.f("ix_trip_runs_photo"),
        "trip_runs",
        ["shift_date"],
        postgresql_where=sa.text("photo_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_trip_runs_photo"), "trip_runs")
    op.drop_table("trip_links")

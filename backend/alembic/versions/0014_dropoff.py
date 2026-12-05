"""Высадка: когда и как отмечена (GPS, водитель, админ, не подтверждено GPS)

Revision ID: 0014
Revises: 0013
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "trip_run_people", sa.Column("dropped_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("trip_run_people", sa.Column("drop_source", sa.String(12), nullable=True))
    op.create_check_constraint(
        op.f("ck_trip_run_people_drop_source_allowed"),
        "trip_run_people",
        "drop_source IS NULL OR drop_source IN ('gps', 'driver', 'admin', 'unconfirmed')",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_trip_run_people_drop_source_allowed"), "trip_run_people", type_="check"
    )
    op.drop_column("trip_run_people", "drop_source")
    op.drop_column("trip_run_people", "dropped_at")

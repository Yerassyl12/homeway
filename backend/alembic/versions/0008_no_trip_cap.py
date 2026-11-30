"""Число рейсов водителя ограничивает только админ компании

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = {
    "driver_assignments": ("daily_trips IS NULL OR daily_trips {}", "daily_trips"),
    "shift_driver_targets": ("trips {}", "trips"),
}


def _replace(rule: str) -> None:
    for table, (condition, _) in TABLES.items():
        name = op.f(f"ck_{table}_trips_range")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, condition.format(rule))


def upgrade() -> None:
    _replace(">= 1")


def downgrade() -> None:
    for table, (_, column) in TABLES.items():
        op.execute(f"UPDATE {table} SET {column} = 10 WHERE {column} > 10")  # noqa: S608
    _replace("BETWEEN 1 AND 10")

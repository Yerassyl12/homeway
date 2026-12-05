"""Адреса Алматы для поиска по написанному адресу + новый способ «address»

Revision ID: 0016
Revises: 0015
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "location_source IN ('2gis_link', 'coordinates', 'map_pin')"
NEW = "location_source IN ('2gis_link', 'coordinates', 'map_pin', 'address')"


def _sources(rule: str) -> None:
    for table, nullable in (("employees", False), ("driver_profiles", True)):
        name = op.f(f"ck_{table}_location_source_allowed")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(
            name, table, f"location_source IS NULL OR {rule}" if nullable else rule
        )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    _sources(NEW)
    op.create_table(
        "addresses",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("street", sa.String(200), nullable=False),
        sa.Column("housenumber", sa.String(40), nullable=True),
        sa.Column("street_key", sa.String(200), nullable=False),
        sa.Column("number_key", sa.String(40), nullable=True),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_addresses")),
    )
    op.create_index(
        "ix_addresses_street_key_trgm",
        "addresses",
        ["street_key"],
        postgresql_using="gin",
        postgresql_ops={"street_key": "gin_trgm_ops"},
    )
    op.create_index("ix_addresses_number_key", "addresses", ["number_key"])


def downgrade() -> None:
    op.drop_table("addresses")
    op.execute("UPDATE employees SET location_source = 'map_pin' WHERE location_source = 'address'")
    op.execute(
        "UPDATE driver_profiles SET location_source = 'map_pin' WHERE location_source = 'address'"
    )
    _sources(OLD)

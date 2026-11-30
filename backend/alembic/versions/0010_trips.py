"""Ход рейса: постоянный номер, шаги, нажатия, подтверждение плана, номер админа

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("plan_trips", sa.Column("run_id", sa.Uuid(), nullable=True))
    op.execute("UPDATE plan_trips SET run_id = id")
    op.alter_column("plan_trips", "run_id", nullable=False)
    op.create_index(op.f("ix_plan_trips_run_id"), "plan_trips", ["run_id"])
    op.create_table(
        "trip_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shift_date", sa.Date(), nullable=False),
        sa.Column("driver_id", sa.Uuid(), nullable=True),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(220), nullable=False),
        sa.Column("meeting_at", TS, nullable=False),
        sa.Column("step", sa.String(16), nullable=True),
        sa.Column("heading_at", TS, nullable=True),
        sa.Column("arrived_at", TS, nullable=True),
        sa.Column("departed_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("photo_key", sa.String(64), nullable=True),
        sa.Column("by_admin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "cancelled_items",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("stopped_at", TS, nullable=True),
        sa.Column("stop_reason", sa.String(300), nullable=True),
        sa.CheckConstraint(
            "step IS NULL OR step IN ('heading', 'waiting', 'driving', 'done', 'cancelled')",
            name=op.f("ck_trip_runs_step_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["driver_id"], ["users.id"], name=op.f("fk_trip_runs_driver_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["venue_id"], ["venues.id"], name=op.f("fk_trip_runs_venue_id_venues")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trip_runs")),
    )
    op.create_index(op.f("ix_trip_runs_shift_date"), "trip_runs", ["shift_date"])
    op.create_index(op.f("ix_trip_runs_driver_id"), "trip_runs", ["driver_id"])
    op.create_table(
        "trip_run_people",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("came", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["trip_runs.id"], name=op.f("fk_trip_run_people_run_id_trip_runs")
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["night_request_items.id"],
            name=op.f("fk_trip_run_people_item_id_night_request_items"),
        ),
        sa.PrimaryKeyConstraint("run_id", "item_id", name=op.f("pk_trip_run_people")),
    )
    op.create_table(
        "trip_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("phone_at", TS, nullable=False),
        sa.Column("at", TS, nullable=False),
        sa.Column("received_at", TS, nullable=False),
        sa.Column("error", sa.String(40), nullable=True),
        sa.Column("message", sa.String(300), nullable=True),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_trip_events_actor_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trip_events")),
    )
    op.create_index(op.f("ix_trip_events_run_id"), "trip_events", ["run_id"])
    op.create_table(
        "plan_acks",
        sa.Column("shift_date", sa.Date(), nullable=False),
        sa.Column("driver_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("acked_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["driver_id"], ["users.id"], name=op.f("fk_plan_acks_driver_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["plans.id"], name=op.f("fk_plan_acks_plan_id_plans")
        ),
        sa.PrimaryKeyConstraint("shift_date", "driver_id", name=op.f("pk_plan_acks")),
    )
    op.create_table(
        "company_settings",
        sa.Column("id", sa.SmallInteger(), nullable=False, autoincrement=False),
        sa.Column("contact_phone", sa.String(20), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_settings")),
    )


def downgrade() -> None:
    for table in ("company_settings", "plan_acks", "trip_events", "trip_run_people", "trip_runs"):
        op.drop_table(table)
    op.drop_index(op.f("ix_plan_trips_run_id"), "plan_trips")
    op.drop_column("plan_trips", "run_id")

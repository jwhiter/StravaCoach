"""Phase 5 training plans, weeks, and workouts

Revision ID: 0003_phase5_training_plans
Revises: 0002_phase3_strava
Create Date: 2026-12-12

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_phase5_training_plans"
down_revision: Union[str, None] = "0002_phase3_strava"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "training_plans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("race_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("total_weeks", sa.Integer(), nullable=False),
        sa.Column("realism_assessment", sa.Text(), nullable=False),
        sa.Column("modification_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["race_id"], ["races.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_training_plans_race_id"), "training_plans", ["race_id"], unique=False)
    op.create_index(op.f("ix_training_plans_user_id"), "training_plans", ["user_id"], unique=False)

    op.create_table(
        "training_weeks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("week_number", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("phase", sa.String(length=30), nullable=False),
        sa.Column("target_distance_km", sa.Float(), nullable=False),
        sa.Column("target_sessions", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["plan_id"], ["training_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_training_weeks_plan_id"), "training_weeks", ["plan_id"], unique=False)

    op.create_table(
        "workouts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("week_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("workout_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("target_distance_km", sa.Float(), nullable=True),
        sa.Column("target_duration_minutes", sa.Integer(), nullable=True),
        sa.Column("target_pace_min_sec_km", sa.Float(), nullable=True),
        sa.Column("target_pace_max_sec_km", sa.Float(), nullable=True),
        sa.Column("target_hr_min", sa.Integer(), nullable=True),
        sa.Column("target_hr_max", sa.Integer(), nullable=True),
        sa.Column("warmup", sa.Text(), nullable=True),
        sa.Column("main_set", sa.Text(), nullable=True),
        sa.Column("recovery_intervals", sa.Text(), nullable=True),
        sa.Column("cooldown", sa.Text(), nullable=True),
        sa.Column("intensity", sa.String(length=20), nullable=False),
        sa.Column("expected_load", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["plan_id"], ["training_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["week_id"], ["training_weeks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_workouts_plan_id"), "workouts", ["plan_id"], unique=False)
    op.create_index(op.f("ix_workouts_scheduled_date"), "workouts", ["scheduled_date"], unique=False)
    op.create_index(op.f("ix_workouts_user_id"), "workouts", ["user_id"], unique=False)
    op.create_index(op.f("ix_workouts_week_id"), "workouts", ["week_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_workouts_week_id"), table_name="workouts")
    op.drop_index(op.f("ix_workouts_user_id"), table_name="workouts")
    op.drop_index(op.f("ix_workouts_scheduled_date"), table_name="workouts")
    op.drop_index(op.f("ix_workouts_plan_id"), table_name="workouts")
    op.drop_table("workouts")
    op.drop_index(op.f("ix_training_weeks_plan_id"), table_name="training_weeks")
    op.drop_table("training_weeks")
    op.drop_index(op.f("ix_training_plans_user_id"), table_name="training_plans")
    op.drop_index(op.f("ix_training_plans_race_id"), table_name="training_plans")
    op.drop_table("training_plans")

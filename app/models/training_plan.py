from datetime import UTC, date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class TrainingPlan(Base):
    """Versioned, periodized training plan for a target race."""

    __tablename__ = "training_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    race_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("races.id", ondelete="CASCADE"), index=True, nullable=False
    )

    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_weeks: Mapped[int] = mapped_column(Integer, nullable=False)
    realism_assessment: Mapped[str] = mapped_column(Text, nullable=False)
    modification_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    user = relationship("User", back_populates="training_plans")
    race = relationship("Race", back_populates="training_plans")

    @property
    def race_name(self) -> str:
        return self.race.name if self.race else "Training plan"

    weeks = relationship(
        "TrainingWeek",
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="TrainingWeek.week_number",
    )


class TrainingWeek(Base):
    """Single training week within a periodized plan."""

    __tablename__ = "training_weeks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    plan_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("training_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    week_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    phase: Mapped[str] = mapped_column(String(30), nullable=False)
    target_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    target_sessions: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    plan = relationship("TrainingPlan", back_populates="weeks")
    workouts = relationship(
        "Workout",
        back_populates="week",
        cascade="all, delete-orphan",
        order_by="Workout.scheduled_date",
    )


class Workout(Base):
    """Individual planned workout session."""

    __tablename__ = "workouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    week_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("training_weeks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plan_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("training_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    scheduled_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    workout_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    target_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_pace_min_sec_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_pace_max_sec_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_hr_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_hr_max: Mapped[int | None] = mapped_column(Integer, nullable=True)

    warmup: Mapped[str | None] = mapped_column(Text, nullable=True)
    main_set: Mapped[str | None] = mapped_column(Text, nullable=True)
    recovery_intervals: Mapped[str | None] = mapped_column(Text, nullable=True)
    cooldown: Mapped[str | None] = mapped_column(Text, nullable=True)

    intensity: Mapped[str] = mapped_column(String(20), nullable=False)
    expected_load: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="planned", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    week = relationship("TrainingWeek", back_populates="workouts")

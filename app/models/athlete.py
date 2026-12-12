from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class AthleteProfile(Base):
    """Persistent athlete profile for training personalization."""

    __tablename__ = "athlete_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    # Personal information relevant to training
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(50), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Running experience & personal bests
    experience_level: Mapped[str | None] = mapped_column(String(50), nullable=True)
    years_running: Mapped[float | None] = mapped_column(Float, nullable=True)
    personal_bests: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    # Training preferences & weekly availability
    weekly_availability_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    preferred_training_days: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    preferred_rest_days: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    # Goals & voluntary limitations
    primary_goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    user = relationship("User", back_populates="athlete_profile")

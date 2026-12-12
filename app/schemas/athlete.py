from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AthleteProfileUpdate(BaseModel):
    """Schema for updating the authenticated athlete's profile."""

    age: int | None = Field(default=None, ge=10, le=120)
    gender: str | None = Field(default=None, max_length=50)
    height_cm: float | None = Field(default=None, gt=0, le=300)
    weight_kg: float | None = Field(default=None, gt=0, le=500)

    experience_level: str | None = Field(default=None, max_length=50)
    years_running: float | None = Field(default=None, ge=0, le=100)
    personal_bests: dict[str, Any] | None = None

    weekly_availability_hours: float | None = Field(default=None, ge=0, le=168)
    preferred_training_days: list[str] | None = None
    preferred_rest_days: list[str] | None = None

    primary_goal: str | None = None
    limitations: str | None = None


class AthleteProfileResponse(BaseModel):
    """Public representation of an athlete profile."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    age: int | None
    gender: str | None
    height_cm: float | None
    weight_kg: float | None
    experience_level: str | None
    years_running: float | None
    personal_bests: dict[str, Any] | None
    weekly_availability_hours: float | None
    preferred_training_days: list[str] | None
    preferred_rest_days: list[str] | None
    primary_goal: str | None
    limitations: str | None
    created_at: datetime
    updated_at: datetime

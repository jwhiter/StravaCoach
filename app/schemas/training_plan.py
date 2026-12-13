from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

WorkoutStatus = Literal["planned", "completed", "skipped", "modified"]


class TrainingPlanGenerateRequest(BaseModel):
    """Request to generate a periodized training plan for a target race."""

    race_id: int
    start_date: date | None = None
    run_days_per_week: int = Field(default=3, ge=3, le=5)
    include_strength: bool = False


class WorkoutUpdate(BaseModel):
    """Schema for updating an individual workout."""

    scheduled_date: date | None = None
    status: WorkoutStatus | None = None
    title: str | None = None
    description: str | None = None


class WorkoutResponse(BaseModel):
    """Public representation of a planned workout."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    week_id: int
    plan_id: int
    scheduled_date: date
    workout_type: str
    title: str
    objective: str
    description: str
    target_distance_km: float | None
    target_duration_minutes: int | None
    target_pace_min_sec_km: float | None
    target_pace_max_sec_km: float | None
    target_hr_min: int | None
    target_hr_max: int | None
    warmup: str | None
    main_set: str | None
    recovery_intervals: str | None
    cooldown: str | None
    intensity: str
    expected_load: float
    status: str
    completed_at: datetime | None


class TrainingWeekResponse(BaseModel):
    """Public representation of a training week."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    week_number: int
    start_date: date
    phase: str
    target_distance_km: float
    target_sessions: int
    notes: str | None
    workouts: list[WorkoutResponse] = []


class TrainingPlanResponse(BaseModel):
    """Public representation of a complete training plan."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    race_id: int
    race_name: str
    version: int
    status: str
    start_date: date
    end_date: date
    total_weeks: int
    realism_assessment: str
    modification_reason: str | None
    created_at: datetime
    updated_at: datetime
    weeks: list[TrainingWeekResponse] = []

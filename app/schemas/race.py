from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RaceType = Literal["5k", "10k", "half_marathon", "marathon", "other"]
RacePriority = Literal["A", "B", "C"]


class RaceCreate(BaseModel):
    """Schema for creating a target race."""

    name: str = Field(..., min_length=1, max_length=255)
    distance_meters: float = Field(..., gt=0, le=500000)
    race_date: date
    location: str | None = Field(default=None, max_length=255)
    elevation_gain_m: float | None = Field(default=None, ge=0)
    race_type: RaceType
    target_time_seconds: int | None = Field(default=None, gt=0)
    priority: RacePriority = "A"


class RaceUpdate(BaseModel):
    """Schema for updating a target race."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    distance_meters: float | None = Field(default=None, gt=0, le=500000)
    race_date: date | None = None
    location: str | None = Field(default=None, max_length=255)
    elevation_gain_m: float | None = Field(default=None, ge=0)
    race_type: RaceType | None = None
    target_time_seconds: int | None = Field(default=None, gt=0)
    priority: RacePriority | None = None


class RaceResponse(BaseModel):
    """Public representation of a target race with preparation assessment."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    distance_meters: float
    race_date: date
    location: str | None
    elevation_gain_m: float | None
    race_type: str
    target_time_seconds: int | None
    priority: str
    days_until_race: int
    weeks_until_race: float
    is_preparation_sufficient: bool
    preparation_assessment: str
    created_at: datetime
    updated_at: datetime

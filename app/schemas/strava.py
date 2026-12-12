from datetime import datetime

from pydantic import BaseModel, ConfigDict


class StravaAuthUrlResponse(BaseModel):
    """Strava OAuth2 authorization URL."""

    authorize_url: str


class StravaConnectionStatus(BaseModel):
    """Public Strava connection and sync status (never exposes tokens)."""

    model_config = ConfigDict(from_attributes=True)

    connected: bool
    strava_athlete_id: int | None = None
    scope: str | None = None
    last_synced_at: datetime | None = None
    sync_status: str = "disconnected"
    last_sync_error: str | None = None


class StravaSyncResponse(BaseModel):
    """Result of a Strava activity synchronization run."""

    imported_count: int
    updated_count: int
    sync_status: str
    last_synced_at: datetime | None = None


class CsvImportSummary(BaseModel):
    """Summary of a Strava activities.csv import."""

    imported_count: int
    skipped_count: int
    failed_count: int
    errors: list[str] = []


class ActivityResponse(BaseModel):
    """Normalized Strava activity representation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    strava_activity_id: int
    name: str
    activity_type: str
    start_date: datetime
    distance_meters: float
    moving_time_seconds: int
    elapsed_time_seconds: int
    total_elevation_gain_m: float | None
    average_speed_mps: float | None
    max_speed_mps: float | None
    average_heartrate: float | None
    max_heartrate: float | None
    suffer_score: float | None

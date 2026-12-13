from datetime import date
from typing import Literal

from pydantic import BaseModel

ConfidenceLevel = Literal["high", "medium", "low", "insufficient_data"]


class MetricWithConfidence(BaseModel):
    """A derived or estimated metric with explicit confidence and methodology."""

    value: float | None = None
    confidence: ConfidenceLevel
    is_estimate: bool = True
    method: str
    data_points: int


class WeeklyVolumePoint(BaseModel):
    """Aggregated running volume for a single ISO week."""

    week_start: date
    distance_km: float
    sessions: int
    long_run_km: float
    elevation_gain_m: float


class MonthlyVolumePoint(BaseModel):
    """Aggregated running volume for a calendar month."""

    month: str
    distance_km: float
    sessions: int
    elevation_gain_m: float


class IntensityDistribution(BaseModel):
    """Easy / moderate / hard training distribution."""

    easy_pct: float
    moderate_pct: float
    hard_pct: float
    method: str
    data_points: int


class PaceSummary(BaseModel):
    """Pace statistics and distribution across valid runs."""

    average_pace_sec_per_km: float | None = None
    median_pace_sec_per_km: float | None = None
    pace_trend_sec_per_km: float | None = None
    buckets: dict[str, int]


class HeartRateSummary(BaseModel):
    """Heart-rate statistics when HR data is available."""

    available_sessions: int
    total_sessions: int
    average_hr: float | None = None
    max_observed_hr: float | None = None


class RacePrediction(BaseModel):
    """Estimated current race performance and best historical activity equivalent."""

    race_type: str
    distance_km: float
    predicted_time_seconds: int | None = None
    predicted_pace_sec_per_km: float | None = None
    historical_best_time_seconds: int | None = None
    historical_best_pace_sec_per_km: float | None = None
    historical_activity_date: date | None = None
    historical_activity_name: str | None = None
    historical_reference_distance_km: float | None = None
    best_recorded_time_seconds: int | None = None
    best_recorded_pace_sec_per_km: float | None = None
    best_recorded_activity_date: date | None = None
    best_recorded_activity_name: str | None = None
    best_recorded_distance_km: float | None = None
    endurance_adjustment_pct: float = 0.0
    historical_endurance_adjustment_pct: float = 0.0
    longest_recent_run_km: float | None = None
    longest_historical_run_km: float | None = None
    confidence: ConfidenceLevel
    basis: str


class PerformanceAnalysisResponse(BaseModel):
    """Complete deterministic performance analysis for an athlete."""

    window_days: int
    total_runs: int
    excluded_activities: int
    weekly_volume: list[WeeklyVolumePoint]
    monthly_volume: list[MonthlyVolumePoint]
    average_weekly_km: float
    sessions_per_week: float
    consistency_score: float
    long_run_progression_km: list[float]
    pace_summary: PaceSummary
    heart_rate_summary: HeartRateSummary
    intensity_distribution: IntensityDistribution
    total_elevation_gain_m: float
    elevation_per_km_m: float
    threshold_pace: MetricWithConfidence
    race_predictions: list[RacePrediction]


class YearSummary(BaseModel):
    """Annual running summary for year-over-year comparison."""

    year: int
    total_distance_km: float
    total_runs: int
    avg_weekly_km: float
    avg_pace_sec_per_km: float | None = None
    longest_run_km: float
    elevation_gain_m: float
    active_weeks: int
    total_weeks_in_period: int
    monthly_km: list[float]
    cumulative_km: list[float]
    monthly_pace_sec_per_km: list[float | None]


class YearOverYearResponse(BaseModel):
    """Year-over-year running comparison with optional YTD alignment."""

    available_years: list[int]
    ytd_applied: bool
    cutoff_label: str
    primary: YearSummary
    comparison: YearSummary | None = None
    distance_delta_pct: float | None = None
    runs_delta_pct: float | None = None
    elevation_delta_pct: float | None = None

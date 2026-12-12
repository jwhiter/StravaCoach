from datetime import UTC, date, datetime, timedelta

from app.models.strava import Activity
from app.services.performance_service import analyze_performance


def _make_run(
    days_ago: int,
    distance_m: float,
    moving_s: int,
    hr: float | None = None,
    max_hr: float | None = None,
    elev: float | None = 20.0,
    activity_type: str = "Run",
) -> Activity:
    start = datetime.now(UTC) - timedelta(days=days_ago)
    return Activity(
        user_id=1,
        strava_activity_id=days_ago * 100 + int(distance_m),
        name=f"Run {days_ago}",
        activity_type=activity_type,
        start_date=start,
        distance_meters=distance_m,
        moving_time_seconds=moving_s,
        elapsed_time_seconds=moving_s + 30,
        total_elevation_gain_m=elev,
        average_heartrate=hr,
        max_heartrate=max_hr,
    )


def test_empty_activities() -> None:
    res = analyze_performance([], window_days=90)
    assert res.total_runs == 0
    assert res.threshold_pace.confidence == "insufficient_data"
    assert all(p.confidence == "insufficient_data" for p in res.race_predictions)


def test_excludes_non_running_and_tiny_activities() -> None:
    acts = [
        _make_run(2, 10000, 2700, activity_type="Run"),
        _make_run(3, 300, 120, activity_type="Run"),  # too short
        _make_run(4, 25000, 3600, activity_type="Ride"),  # cycling
    ]
    res = analyze_performance(acts, window_days=30, today=date.today())
    assert res.total_runs == 1
    assert res.excluded_activities == 2


def test_threshold_and_riegel_predictions_without_hr() -> None:
    acts = [
        _make_run(20, 8000, 2400),
        _make_run(16, 10000, 2800),
        _make_run(12, 6000, 1800),
        _make_run(8, 12000, 3600),
        _make_run(4, 5000, 1250),  # 4:10/km sustained
    ]
    res = analyze_performance(acts, window_days=30, today=date.today())
    assert res.total_runs == 5
    assert res.heart_rate_summary.available_sessions == 0
    assert "Relative pace" in res.intensity_distribution.method
    assert res.threshold_pace.value is not None
    assert res.threshold_pace.confidence == "medium"
    assert len(res.race_predictions) == 4
    assert res.race_predictions[0].predicted_time_seconds is not None

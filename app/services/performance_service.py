from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median

from app.models.strava import Activity
from app.schemas.performance import (
    ConfidenceLevel,
    HeartRateSummary,
    IntensityDistribution,
    MetricWithConfidence,
    MonthlyVolumePoint,
    PaceSummary,
    PerformanceAnalysisResponse,
    RacePrediction,
    WeeklyVolumePoint,
    YearOverYearResponse,
    YearSummary,
)

RUNNING_TYPES = {"Run", "TrailRun", "VirtualRun", "Treadmill", "Carrera"}
RACE_DISTANCES_KM = {
    "1_mile": 1.60934,
    "3k": 3.0,
    "5k": 5.0,
    "10k": 10.0,
    "15k": 15.0,
    "half_marathon": 21.0975,
    "30k": 30.0,
    "marathon": 42.195,
}


def _is_valid_run(activity: Activity) -> bool:
    if (
        activity.activity_type not in RUNNING_TYPES
        or activity.distance_meters < 500.0
        or activity.moving_time_seconds < 60
    ):
        return False
    pace = _pace_sec_per_km(activity)
    # Exclude physiologically implausible GPS glitches (< 2:00/km or > 20:00/km)
    return 120.0 <= pace <= 1200.0


def _pace_sec_per_km(activity: Activity) -> float:
    return activity.moving_time_seconds / (activity.distance_meters / 1000.0)


def _riegel_predict(ref_time_sec: float, ref_dist_km: float, target_dist_km: float) -> int:
    """Riegel's formula: T2 = T1 * (D2 / D1) ^ 1.06."""
    return int(round(ref_time_sec * ((target_dist_km / ref_dist_km) ** 1.06)))


def _endurance_adjusted_prediction(
    activity: Activity,
    target_km: float,
    longest_supported_run_km: float,
) -> tuple[int, float]:
    """Project a race equivalent and temper long extrapolations with logged endurance."""
    reference_km = activity.distance_meters / 1000.0
    base_seconds = _riegel_predict(activity.moving_time_seconds, reference_km, target_km)
    if target_km <= reference_km:
        return base_seconds, 0.0

    # A shorter effort can predict a longer race, but confidence should account
    # for how far the runner has actually built their long run. The adjustment
    # is capped at 10% and fades as recent long runs approach the target distance.
    extrapolation_gap = (target_km - reference_km) / target_km
    endurance_gap = max(0.0, 1.0 - min(longest_supported_run_km, target_km) / target_km)
    adjustment_pct = min(10.0, 12.0 * extrapolation_gap * endurance_gap)
    return int(round(base_seconds * (1.0 + adjustment_pct / 100.0))), round(adjustment_pct, 1)


def _race_predictions(
    recent_runs: list[Activity],
    historical_runs: list[Activity],
) -> list[RacePrediction]:
    minimum_reference_km = {
        "1_mile": 3.0, "3k": 3.0, "5k": 3.0, "10k": 3.0,
        "15k": 5.0, "half_marathon": 5.0, "30k": 10.0, "marathon": 10.0,
    }
    predictions: list[RacePrediction] = []
    longest_recent_km = max((r.distance_meters / 1000 for r in recent_runs), default=0.0)
    longest_historical_km = max((r.distance_meters / 1000 for r in historical_runs), default=0.0)

    def reference_candidates(runs: list[Activity], min_ref_km: float, target_km: float) -> list[Activity]:
        eligible = [r for r in runs if r.distance_meters >= min_ref_km * 1000]
        # Compare like with like: use a recorded distance at least half the target
        # whenever available, and only extrapolate from shorter runs as fallback.
        distance_supported = [r for r in eligible if r.distance_meters / 1000 >= target_km * 0.5]
        return distance_supported or eligible

    def comparable_time(activity: Activity, target_km: float) -> int:
        return _riegel_predict(activity.moving_time_seconds, activity.distance_meters / 1000, target_km)

    for race_type, target_km in RACE_DISTANCES_KM.items():
        min_ref_km = minimum_reference_km[race_type]
        recent_candidates = reference_candidates(recent_runs, min_ref_km, target_km)
        history_candidates = reference_candidates(historical_runs, min_ref_km, target_km)
        # Current goal estimate is based on recent comparable runs, with a
        # conservative endurance penalty only when projecting beyond the run.
        recent_results = [(activity, *_endurance_adjusted_prediction(activity, target_km, longest_recent_km)) for activity in recent_candidates]
        historical_results = [
            (activity, *_endurance_adjusted_prediction(activity, target_km, longest_historical_km))
            for activity in history_candidates
        ]
        recent_ref, estimated_time, recent_adjustment = (
            min(recent_results, key=lambda result: result[1]) if recent_results else (None, None, 0.0)
        )
        historical_ref, historical_time, historical_adjustment = min(historical_results, key=lambda result: result[1]) if historical_results else (None, None, 0.0)
        # The recorded best is explicitly the fastest comparable single
        # activity (without endurance adjustment); it is not the goal estimate.
        recorded_candidates = reference_candidates(historical_runs, min_ref_km, target_km)
        recorded_ref = min(recorded_candidates, key=lambda activity: comparable_time(activity, target_km)) if recorded_candidates else None
        recorded_time = comparable_time(recorded_ref, target_km) if recorded_ref else None
        if recent_ref:
            support_ratio = longest_recent_km / target_km
            confidence: ConfidenceLevel = "high" if len(recent_candidates) >= 8 and support_ratio >= 0.75 else (
                "medium" if support_ratio >= 0.5 or recent_ref.distance_meters / 1000 >= target_km * 0.75
                else "low"
            )
            basis = (
                f"Current estimate from {recent_ref.distance_meters / 1000:.1f} km activity "
                f"on {recent_ref.start_date.date().isoformat()} (Riegel equivalent, "
                f"{recent_adjustment:.1f}% endurance adjustment; longest recent run {longest_recent_km:.1f} km)."
            )
        else:
            confidence = "insufficient_data"
            basis = f"No recent valid run of at least {min_ref_km:.0f} km."

        predictions.append(
            RacePrediction(
                race_type=race_type,
                distance_km=target_km,
                predicted_time_seconds=estimated_time,
                predicted_pace_sec_per_km=round(estimated_time / target_km, 1) if estimated_time else None,
                historical_best_time_seconds=historical_time,
                historical_best_pace_sec_per_km=round(historical_time / target_km, 1) if historical_time else None,
                historical_activity_date=historical_ref.start_date.date() if historical_ref else None,
                historical_activity_name=historical_ref.name if historical_ref else None,
                historical_reference_distance_km=round(historical_ref.distance_meters / 1000, 2) if historical_ref else None,
                best_recorded_time_seconds=recorded_time,
                best_recorded_pace_sec_per_km=round(recorded_time / target_km, 1) if recorded_time else None,
                best_recorded_activity_date=recorded_ref.start_date.date() if recorded_ref else None,
                best_recorded_activity_name=recorded_ref.name if recorded_ref else None,
                best_recorded_distance_km=round(recorded_ref.distance_meters / 1000, 2) if recorded_ref else None,
                endurance_adjustment_pct=recent_adjustment,
                historical_endurance_adjustment_pct=historical_adjustment,
                longest_recent_run_km=round(longest_recent_km, 2) if recent_runs else None,
                longest_historical_run_km=round(longest_historical_km, 2) if historical_runs else None,
                confidence=confidence,
                basis=basis,
            )
        )
    return predictions


def analyze_performance(
    activities: list[Activity],
    window_days: int = 90,
    today: date | None = None,
) -> PerformanceAnalysisResponse:
    """Compute deterministic running performance metrics from synchronized activities."""
    ref_today = today or datetime.now(UTC).date()
    cutoff = ref_today - timedelta(days=window_days)

    in_window = [a for a in activities if a.start_date.date() >= cutoff]
    historical_runs = [a for a in activities if _is_valid_run(a)]
    valid_runs = sorted(
        [a for a in in_window if _is_valid_run(a)],
        key=lambda a: a.start_date,
    )
    excluded = len(in_window) - len(valid_runs)

    if not valid_runs:
        return PerformanceAnalysisResponse(
            window_days=window_days,
            total_runs=0,
            excluded_activities=excluded,
            weekly_volume=[],
            monthly_volume=[],
            average_weekly_km=0.0,
            sessions_per_week=0.0,
            consistency_score=0.0,
            long_run_progression_km=[],
            pace_summary=PaceSummary(buckets={}),
            heart_rate_summary=HeartRateSummary(available_sessions=0, total_sessions=0),
            intensity_distribution=IntensityDistribution(
                easy_pct=0.0,
                moderate_pct=0.0,
                hard_pct=0.0,
                method="No valid runs in window",
                data_points=0,
            ),
            total_elevation_gain_m=0.0,
            elevation_per_km_m=0.0,
            threshold_pace=MetricWithConfidence(
                value=None,
                confidence="insufficient_data",
                method="Requires at least 5 valid runs",
                data_points=0,
            ),
            race_predictions=_race_predictions([], historical_runs),
        )

    # Weekly & monthly aggregation
    weekly_map: dict[date, list[Activity]] = defaultdict(list)
    monthly_map: dict[str, list[Activity]] = defaultdict(list)
    for run in valid_runs:
        d = run.start_date.date()
        week_start = d - timedelta(days=d.weekday())
        weekly_map[week_start].append(run)
        monthly_map[d.strftime("%Y-%m")].append(run)

    weekly_volume = [
        WeeklyVolumePoint(
            week_start=ws,
            distance_km=round(sum(r.distance_meters for r in runs) / 1000.0, 2),
            sessions=len(runs),
            long_run_km=round(max(r.distance_meters for r in runs) / 1000.0, 2),
            elevation_gain_m=round(sum(r.total_elevation_gain_m or 0.0 for r in runs), 1),
        )
        for ws, runs in sorted(weekly_map.items())
    ]

    monthly_volume = [
        MonthlyVolumePoint(
            month=m,
            distance_km=round(sum(r.distance_meters for r in runs) / 1000.0, 2),
            sessions=len(runs),
            elevation_gain_m=round(sum(r.total_elevation_gain_m or 0.0 for r in runs), 1),
        )
        for m, runs in sorted(monthly_map.items())
    ]

    total_km = sum(r.distance_meters for r in valid_runs) / 1000.0
    total_weeks = max(window_days / 7.0, 1.0)
    avg_weekly_km = round(total_km / total_weeks, 2)
    sessions_per_week = round(len(valid_runs) / total_weeks, 2)
    active_weeks = sum(1 for w in weekly_volume if w.sessions >= 2)
    consistency_score = round(min(100.0, (active_weeks / total_weeks) * 100.0), 1)
    long_run_progression = [w.long_run_km for w in weekly_volume]

    # Weighted average pace: total moving time (s) / total distance (km)
    paces = [_pace_sec_per_km(r) for r in valid_runs]
    total_moving_sec = sum(r.moving_time_seconds for r in valid_runs)
    avg_pace = round(total_moving_sec / total_km, 1) if total_km > 0 else None
    med_pace = round(median(paces), 1)
    pace_trend: float | None = None
    if len(paces) >= 4:
        mid = len(paces) // 2
        pace_trend = round((sum(paces[mid:]) / len(paces[mid:])) - (sum(paces[:mid]) / mid), 1)

    buckets = {
        "<4:00/km": sum(1 for p in paces if p < 240),
        "4:00-5:00/km": sum(1 for p in paces if 240 <= p < 300),
        "5:00-6:00/km": sum(1 for p in paces if 300 <= p < 360),
        ">6:00/km": sum(1 for p in paces if p >= 360),
    }

    # Heart-rate summary
    hr_runs = [r for r in valid_runs if r.average_heartrate is not None]
    max_hr_vals = [r.max_heartrate for r in valid_runs if r.max_heartrate is not None]
    hr_summary = HeartRateSummary(
        available_sessions=len(hr_runs),
        total_sessions=len(valid_runs),
        average_hr=round(sum(r.average_heartrate for r in hr_runs) / len(hr_runs), 1)  # type: ignore[arg-type]
        if hr_runs
        else None,
        max_observed_hr=max(max_hr_vals) if max_hr_vals else None,
    )

    # Intensity distribution (time-weighted; HR-based when >= 50% of runs have HR, else pace-based)
    if len(hr_runs) >= max(1, len(valid_runs) // 2) and hr_summary.max_observed_hr:
        max_hr = hr_summary.max_observed_hr
        easy_t = sum(r.moving_time_seconds for r in hr_runs if r.average_heartrate < 0.75 * max_hr)  # type: ignore[operator]
        mod_t = sum(r.moving_time_seconds for r in hr_runs if 0.75 * max_hr <= r.average_heartrate <= 0.87 * max_hr)  # type: ignore[operator]
        total_t = max(sum(r.moving_time_seconds for r in hr_runs), 1)
        hard_t = max(0, total_t - easy_t - mod_t)
        intensity = IntensityDistribution(
            easy_pct=round(easy_t / total_t * 100, 1),
            moderate_pct=round(mod_t / total_t * 100, 1),
            hard_pct=round(hard_t / total_t * 100, 1),
            method="Estimated HR zones (<75%, 75-87%, >87% of observed max HR, time-weighted)",
            data_points=len(hr_runs),
        )
    else:
        easy_t = sum(r.moving_time_seconds for r in valid_runs if _pace_sec_per_km(r) > med_pace * 1.05)
        hard_t = sum(r.moving_time_seconds for r in valid_runs if _pace_sec_per_km(r) < med_pace * 0.92)
        total_t = max(sum(r.moving_time_seconds for r in valid_runs), 1)
        mod_t = max(0, total_t - easy_t - hard_t)
        intensity = IntensityDistribution(
            easy_pct=round(easy_t / total_t * 100, 1),
            moderate_pct=round(mod_t / total_t * 100, 1),
            hard_pct=round(hard_t / total_t * 100, 1),
            method="Relative pace-based estimate vs median pace (>105% easy, 92-105% moderate, <92% hard, time-weighted)",
            data_points=len(valid_runs),
        )

    total_elev = round(sum(r.total_elevation_gain_m or 0.0 for r in valid_runs), 1)
    elev_per_km = round(total_elev / total_km, 1) if total_km > 0 else 0.0

    # Threshold pace estimate
    sustained = [r for r in valid_runs if r.distance_meters >= 5000 and r.moving_time_seconds >= 1200]
    if len(valid_runs) >= 5 and sustained:
        best_pace = min(_pace_sec_per_km(r) for r in sustained)
        conf: ConfidenceLevel = "high" if len(valid_runs) >= 10 else "medium"
        threshold = MetricWithConfidence(
            value=round(best_pace * 1.03, 1),
            confidence=conf,
            method="103% of fastest sustained run (>=5 km, >=20 min)",
            data_points=len(sustained),
        )
    else:
        threshold = MetricWithConfidence(
            value=None,
            confidence="insufficient_data",
            method="Requires >=5 valid runs and >=1 sustained run (>=5 km, >=20 min)",
            data_points=len(valid_runs),
        )

    return PerformanceAnalysisResponse(
        window_days=window_days,
        total_runs=len(valid_runs),
        excluded_activities=excluded,
        weekly_volume=weekly_volume,
        monthly_volume=monthly_volume,
        average_weekly_km=avg_weekly_km,
        sessions_per_week=sessions_per_week,
        consistency_score=consistency_score,
        long_run_progression_km=long_run_progression,
        pace_summary=PaceSummary(
            average_pace_sec_per_km=avg_pace,
            median_pace_sec_per_km=med_pace,
            pace_trend_sec_per_km=pace_trend,
            buckets=buckets,
        ),
        heart_rate_summary=hr_summary,
        intensity_distribution=intensity,
        total_elevation_gain_m=total_elev,
        elevation_per_km_m=elev_per_km,
        threshold_pace=threshold,
        race_predictions=_race_predictions(valid_runs, historical_runs),
    )


def _summarize_year(
    runs: list[Activity],
    year: int,
    max_month: int,
    max_day: int,
    ytd: bool,
) -> YearSummary:
    year_runs = [
        r
        for r in runs
        if r.start_date.year == year
        and (not ytd or (r.start_date.month, r.start_date.day) <= (max_month, max_day))
    ]
    monthly_km = [0.0] * 12
    monthly_time = [0] * 12
    weeks_active: set[int] = set()

    for r in year_runs:
        m_idx = r.start_date.month - 1
        km = r.distance_meters / 1000.0
        monthly_km[m_idx] += km
        monthly_time[m_idx] += r.moving_time_seconds
        weeks_active.add(r.start_date.isocalendar().week)

    monthly_km = [round(x, 2) for x in monthly_km]
    cumulative_km: list[float] = []
    running_total = 0.0
    for km in monthly_km:
        running_total += km
        cumulative_km.append(round(running_total, 2))

    monthly_pace = [
        round(monthly_time[i] / monthly_km[i], 1) if monthly_km[i] > 0 else None
        for i in range(12)
    ]
    total_km = round(sum(monthly_km), 2)
    total_sec = sum(monthly_time)
    avg_pace = round(total_sec / total_km, 1) if total_km > 0 else None
    longest = round(max((r.distance_meters / 1000.0 for r in year_runs), default=0.0), 2)
    elev = round(sum(r.total_elevation_gain_m or 0.0 for r in year_runs), 1)
    weeks_elapsed = max(1.0, (date(year, max_month, max_day) - date(year, 1, 1)).days / 7.0) if ytd else 52.0

    return YearSummary(
        year=year,
        total_distance_km=total_km,
        total_runs=len(year_runs),
        avg_weekly_km=round(total_km / weeks_elapsed, 2),
        avg_pace_sec_per_km=avg_pace,
        longest_run_km=longest,
        elevation_gain_m=elev,
        active_weeks=len(weeks_active),
        total_weeks_in_period=max(1, int(round(weeks_elapsed))),
        monthly_km=monthly_km,
        cumulative_km=cumulative_km,
        monthly_pace_sec_per_km=monthly_pace,
    )


def compute_year_over_year(
    activities: list[Activity],
    year: int,
    compare_year: int | None = None,
    ytd: bool = True,
    today: date | None = None,
) -> YearOverYearResponse:
    """Compute deterministic year-over-year running comparison with optional YTD alignment."""
    ref = today or datetime.now(UTC).date()
    valid_runs = [a for a in activities if _is_valid_run(a)]
    available_years = sorted({r.start_date.year for r in valid_runs}, reverse=True)
    if year not in available_years and available_years:
        available_years = sorted({*available_years, year}, reverse=True)

    primary = _summarize_year(valid_runs, year, ref.month, ref.day, ytd=ytd)
    comparison = (
        _summarize_year(valid_runs, compare_year, ref.month, ref.day, ytd=ytd)
        if compare_year is not None
        else None
    )

    def _pct(curr: float, prev: float) -> float | None:
        if prev <= 0:
            return None
        return round(((curr - prev) / prev) * 100.0, 1)

    return YearOverYearResponse(
        available_years=available_years or [year],
        ytd_applied=ytd,
        cutoff_label=f"Jan 1 – {ref.strftime('%b %d')}" if ytd else "Full Year",
        primary=primary,
        comparison=comparison,
        distance_delta_pct=_pct(primary.total_distance_km, comparison.total_distance_km) if comparison else None,
        runs_delta_pct=_pct(primary.total_runs, comparison.total_runs) if comparison else None,
        elevation_delta_pct=_pct(primary.elevation_gain_m, comparison.elevation_gain_m) if comparison else None,
    )

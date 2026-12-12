from datetime import date, timedelta

from app.models.athlete import AthleteProfile
from app.models.race import Race
from app.models.training_plan import TrainingPlan, TrainingWeek, Workout
from app.schemas.performance import PerformanceAnalysisResponse
from app.services.plan_validator import validate_training_plan
from app.services.race_service import assess_race_preparation

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _assign_phase(week_idx: int, total_weeks: int, race_type: str) -> str:
    """Assign periodization phase for a given 0-based week index."""
    taper_weeks = 2 if race_type in {"marathon", "half_marathon"} and total_weeks >= 6 else 1
    if week_idx >= total_weeks - taper_weeks:
        return "taper"
    if total_weeks >= 6 and (week_idx + 1) % 4 == 0:
        return "recovery"
    progress = week_idx / max(total_weeks - taper_weeks, 1)
    if progress < 0.30:
        return "base"
    if progress < 0.55:
        return "aerobic"
    if progress < 0.80:
        return "threshold"
    return "race_specific"


def _pace_targets(
    threshold_pace: float | None, intensity: str
) -> tuple[float | None, float | None]:
    """Return (min_sec_km, max_sec_km) only when threshold_pace is supported by data."""
    if threshold_pace is None:
        return None, None
    if intensity == "easy":
        return round(threshold_pace * 1.18, 1), round(threshold_pace * 1.30, 1)
    if intensity == "moderate":
        return round(threshold_pace * 1.05, 1), round(threshold_pace * 1.15, 1)
    if intensity == "hard":
        return round(threshold_pace * 0.95, 1), round(threshold_pace * 1.03, 1)
    return None, None


def generate_training_plan(
    user_id: int,
    race: Race,
    profile: AthleteProfile | None,
    perf: PerformanceAnalysisResponse,
    start_date: date | None = None,
    version: int = 1,
) -> TrainingPlan:
    """Generate and validate a deterministic, periodized TrainingPlan."""
    plan_start = start_date or date.today()
    days_until, _, _, realism_note = assess_race_preparation(
        race.race_date, race.race_type, today=plan_start
    )
    if days_until <= 0:
        raise ValueError("Cannot generate a training plan for a race in the past or today.")

    total_weeks = max(1, (days_until + 6) // 7)
    base_km = max(15.0, min(perf.average_weekly_km or 20.0, 90.0))
    if profile and profile.weekly_availability_hours:
        # Cap starting volume by available hours (~10 km/hour)
        base_km = min(base_km, max(12.0, profile.weekly_availability_hours * 10.0))

    rest_days = {d.strip().lower() for d in (profile.preferred_rest_days or [])} if profile else set()
    threshold = perf.threshold_pace.value

    plan = TrainingPlan(
        user_id=user_id,
        race_id=race.id,
        version=version,
        status="active",
        start_date=plan_start,
        end_date=race.race_date,
        total_weeks=total_weeks,
        realism_assessment=realism_note,
    )

    current_km = base_km
    for w_idx in range(total_weeks):
        week_start = plan_start + timedelta(days=w_idx * 7)
        phase = _assign_phase(w_idx, total_weeks, race.race_type)

        if w_idx == 0:
            week_km = current_km
        elif phase == "recovery":
            week_km = round(current_km * 0.80, 1)
        elif phase == "taper":
            week_km = round(current_km * 0.65, 1)
        else:
            current_km = round(min(current_km * 1.08, base_km * 1.6), 1)
            week_km = current_km

        # Determine runnable days in this week (respecting preferred_rest_days & race_date)
        runnable_dates: list[date] = []
        rest_dates: list[date] = []
        for d_off in range(7):
            d = week_start + timedelta(days=d_off)
            if d > race.race_date:
                continue
            if d.strftime("%A").lower() in rest_days:
                rest_dates.append(d)
            else:
                runnable_dates.append(d)

        # Ensure at least 1 rest day per week
        if not rest_dates and len(runnable_dates) > 1:
            rest_dates.append(runnable_dates.pop(0))

        n_runs = max(1, min(len(runnable_dates), 4 if week_km < 35 else 5))
        selected_run_dates = runnable_dates[:n_runs]
        extra_rest = runnable_dates[n_runs:]
        all_rest = sorted(rest_dates + extra_rest)

        long_km = round(week_km * 0.32, 1)
        remaining_km = max(0.0, week_km - long_km)
        other_km = round(remaining_km / max(n_runs - 1, 1), 1) if n_runs > 1 else 0.0
        # Adjust long_km so sum matches week_km
        actual_week_km = round(long_km + other_km * max(n_runs - 1, 0), 1)

        week = TrainingWeek(
            week_number=w_idx + 1,
            start_date=week_start,
            phase=phase,
            target_distance_km=actual_week_km,
            target_sessions=n_runs,
            notes=f"{phase.replace('_', ' ').title()} phase",
        )

        for idx, d in enumerate(selected_run_dates):
            is_long = idx == len(selected_run_dates) - 1
            is_quality = (
                not is_long
                and idx == 1
                and phase in {"threshold", "race_specific", "aerobic"}
                and n_runs >= 3
            )
            if is_long:
                w_type, intensity, dist = "long_run", "easy", long_km
                title = "Long Run"
                obj = "Build aerobic endurance and musculoskeletal resilience."
            elif is_quality:
                w_type = "tempo" if phase == "aerobic" else "threshold_intervals"
                intensity, dist = "hard", other_km
                title = "Quality Session"
                obj = "Improve lactate threshold and running economy."
            else:
                w_type, intensity, dist = "easy", "easy", other_km
                title = "Easy Run"
                obj = "Aerobic maintenance and active recovery."

            p_min, p_max = _pace_targets(threshold, intensity)
            week.workouts.append(
                Workout(
                    plan_id=0,
                    user_id=user_id,
                    scheduled_date=d,
                    workout_type=w_type,
                    title=title,
                    objective=obj,
                    description=f"{title}: {dist:.1f} km ({intensity} effort).",
                    target_distance_km=dist,
                    target_duration_minutes=int(round(dist * 6)),
                    target_pace_min_sec_km=p_min,
                    target_pace_max_sec_km=p_max,
                    intensity=intensity,
                    expected_load=round(dist * (1.5 if intensity == "hard" else 1.0), 1),
                    status="planned",
                )
            )

        for d in all_rest:
            week.workouts.append(
                Workout(
                    plan_id=0,
                    user_id=user_id,
                    scheduled_date=d,
                    workout_type="rest",
                    title="Rest Day",
                    objective="Full recovery and adaptation.",
                    description="Rest or light mobility.",
                    target_distance_km=0.0,
                    intensity="rest",
                    expected_load=0.0,
                    status="planned",
                )
            )

        plan.weeks.append(week)

    validate_training_plan(
        plan,
        race_date=race.race_date,
        preferred_rest_days=profile.preferred_rest_days if profile else None,
    )
    return plan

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
    threshold_pace: float | None,
    intensity: str,
    goal_pace: float | None = None,
) -> tuple[float | None, float | None]:
    """Return pace bounds in seconds/km using measured fitness and race goal."""
    if goal_pace is not None:
        if intensity == "easy":
            safe_anchor = max(goal_pace, threshold_pace or goal_pace)
            return round(safe_anchor * 1.18, 1), round(safe_anchor * 1.32, 1)
        if intensity == "moderate":
            return round(goal_pace * 1.04, 1), round(goal_pace * 1.12, 1)
        if intensity == "hard":
            return round(goal_pace * 0.95, 1), round(goal_pace * 1.01, 1)
    if threshold_pace is None:
        return None, None
    if intensity == "easy":
        return round(threshold_pace * 1.18, 1), round(threshold_pace * 1.30, 1)
    if intensity == "moderate":
        return round(threshold_pace * 1.05, 1), round(threshold_pace * 1.15, 1)
    if intensity == "hard":
        return round(threshold_pace * 0.95, 1), round(threshold_pace * 1.03, 1)
    return None, None


def _quality_set(race_type: str, phase: str) -> tuple[str, str, str]:
    """Return a concrete workout title, repetition set, and recovery prescription."""
    if phase == "aerobic":
        return (
            "Tempo Run",
            "3 x 8 min at comfortably hard tempo effort",
            "2 min easy jog between repetitions",
        )
    prescriptions = {
        "5k": ("5 x 800 m at 5K effort", "2 min easy jog between repetitions"),
        "10k": ("5 x 1 km at 10K effort", "2 min easy jog between repetitions"),
        "half_marathon": ("3 x 2 km at goal half-marathon effort", "3 min easy jog between repetitions"),
        "marathon": ("3 x 3 km at goal marathon effort", "1 km easy jog between repetitions"),
    }
    reps, recovery = prescriptions.get(race_type, ("5 x 1 km at threshold effort", "2 min easy jog between repetitions"))
    if phase == "race_specific":
        return "Race-Pace Intervals", reps, recovery
    return "Threshold Intervals", "4 x 6 min at threshold effort", "90 sec easy jog between repetitions"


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
    base_km = max(8.0, min(perf.average_weekly_km or 12.0, 90.0))
    if profile and profile.weekly_availability_hours:
        # Cap starting volume by available hours (~10 km/hour)
        base_km = min(base_km, max(12.0, profile.weekly_availability_hours * 10.0))

    rest_days = {d.strip().lower() for d in (profile.preferred_rest_days or [])} if profile else set()
    threshold = perf.threshold_pace.value or perf.pace_summary.median_pace_sec_per_km
    goal_pace: float | None = None
    if race.target_time_seconds and race.distance_meters > 0:
        requested_pace = race.target_time_seconds / (race.distance_meters / 1000.0)
        prediction = next((p for p in perf.race_predictions if p.race_type == race.race_type), None)
        if prediction and prediction.predicted_time_seconds:
            predicted_pace = prediction.predicted_time_seconds / (race.distance_meters / 1000.0)
            if race.target_time_seconds < prediction.predicted_time_seconds * 0.90:
                realism_note += (
                    " The requested goal is over 10% faster than the current fitness estimate; "
                    "quality paces are capped at the current estimate to keep training progressive."
                )
                requested_pace = max(requested_pace, predicted_pace)
        goal_pace = requested_pace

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
    observed_sessions = round(perf.sessions_per_week) if perf.sessions_per_week else 3
    session_cap = 3 if base_km < 25 else 4 if base_km < 45 else 5
    if profile and profile.weekly_availability_hours:
        session_cap = min(session_cap, max(2, round(profile.weekly_availability_hours * 0.9)))
    session_cap = max(2, min(session_cap, observed_sessions if perf.sessions_per_week else session_cap))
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

        # Select spaced training days, favoring a midweek quality session and a
        # weekend long run while honoring preferred rest days.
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

        if not runnable_dates:
            raise ValueError(f"No available training days in week {w_idx + 1}; check preferred rest days.")
        # A partial race week may have fewer days available than the weekly cap.
        preferred_weekdays = {
            2: [2, 6],
            3: [1, 3, 6],
            4: [0, 2, 4, 6],
            5: [0, 1, 3, 5, 6],
        }
        n_runs = min(len(runnable_dates), session_cap)
        if len(runnable_dates) > 1:
            n_runs = min(n_runs, len(runnable_dates) - 1)
        weekday_order = preferred_weekdays.get(n_runs, list(range(7)))
        preferred_dates = [week_start + timedelta(days=d) for d in weekday_order]
        selected_run_dates = [d for d in preferred_dates if d in runnable_dates][:n_runs]
        if len(selected_run_dates) < n_runs:
            remaining = [d for d in runnable_dates if d not in selected_run_dates]
            selected_run_dates.extend(remaining[: n_runs - len(selected_run_dates)])
        selected_run_dates.sort()
        extra_rest = [d for d in runnable_dates if d not in selected_run_dates]
        # Even a low-volume plan keeps at least one full rest day when possible.
        if not rest_dates and extra_rest:
            rest_dates.append(extra_rest.pop(0))
        all_rest = sorted(rest_dates + extra_rest)

        long_km = round(week_km if n_runs == 1 else week_km * 0.34, 1)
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
            is_quality = not is_long and idx == max(0, len(selected_run_dates) // 2) and phase in {
                "threshold", "race_specific", "aerobic"
            } and n_runs >= 3
            if is_long:
                w_type, intensity, dist = "long_run", "easy", long_km
                title = "Long Run"
                obj = "Build aerobic endurance and musculoskeletal resilience."
            elif is_quality:
                title, main_set, recovery = _quality_set(race.race_type, phase)
                w_type = "tempo" if phase == "aerobic" else "intervals"
                intensity, dist = "hard", other_km
                obj = "Improve lactate threshold and running economy."
            else:
                w_type, intensity, dist = "easy", "easy", other_km
                title = "Easy Run"
                obj = "Aerobic maintenance and active recovery."

            p_min, p_max = _pace_targets(threshold, intensity, goal_pace)
            pace_note = (
                f" Target pace {int(p_min // 60)}:{int(p_min % 60):02d}–{int(p_max // 60)}:{int(p_max % 60):02d}/km."
                if p_min is not None and p_max is not None
                else ""
            )
            description = f"{title}: {dist:.1f} km ({intensity} effort).{pace_note}"
            week.workouts.append(
                Workout(
                    plan_id=0,
                    user_id=user_id,
                    scheduled_date=d,
                    workout_type=w_type,
                    title=title,
                    objective=obj,
                    description=description,
                    target_distance_km=dist,
                    target_duration_minutes=int(round(dist * 6)),
                    target_pace_min_sec_km=p_min,
                    target_pace_max_sec_km=p_max,
                    warmup="10–15 min easy running plus dynamic mobility." if is_quality else None,
                    main_set=main_set if is_quality else None,
                    recovery_intervals=recovery if is_quality else None,
                    cooldown="10 min easy running." if is_quality else None,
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

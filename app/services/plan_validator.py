from datetime import date

from app.models.training_plan import TrainingPlan


class PlanValidationError(Exception):
    """Raised when a generated training plan violates safety or structural rules."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def validate_training_plan(
    plan: TrainingPlan,
    race_date: date,
    preferred_rest_days: list[str] | None = None,
) -> None:
    """Validate a generated TrainingPlan before persistence. Raises PlanValidationError on failure."""
    errors: list[str] = []
    rest_day_set = {d.strip().lower() for d in (preferred_rest_days or [])}

    if plan.total_weeks < 1 or not plan.weeks:
        errors.append("Plan must contain at least 1 training week.")
    if plan.end_date > race_date:
        errors.append("Plan end_date cannot be after race_date.")

    prev_week_km: float | None = None
    prev_was_recovery = False
    peak_km = 0.0

    for week in plan.weeks:
        peak_km = max(peak_km, week.target_distance_km)

        # Check weekly mileage consistency
        workout_km = sum(w.target_distance_km or 0.0 for w in week.workouts)
        if abs(workout_km - week.target_distance_km) > 0.5:
            errors.append(
                f"Week {week.week_number}: target_distance_km ({week.target_distance_km}) "
                f"differs from sum of workouts ({workout_km:.1f})."
            )

        # Check at least 1 rest or recovery day per week
        rest_or_rec = sum(1 for w in week.workouts if w.workout_type in {"rest", "recovery"})
        if len({w.scheduled_date for w in week.workouts}) > 1 and rest_or_rec < 1:
            errors.append(f"Week {week.week_number}: must include at least 1 rest or recovery day.")

        run_sessions = sum(1 for w in week.workouts if w.workout_type not in {"rest", "strength"})
        if run_sessions != week.target_sessions:
            errors.append(
                f"Week {week.week_number}: target_sessions ({week.target_sessions}) "
                f"does not match scheduled sessions ({run_sessions})."
            )
        if run_sessions > 5:
            errors.append(f"Week {week.week_number}: no more than 5 run sessions are allowed.")

        # Check no consecutive hard sessions
        sorted_workouts = sorted(week.workouts, key=lambda w: w.scheduled_date)
        for i in range(1, len(sorted_workouts)):
            if (
                sorted_workouts[i - 1].intensity == "hard"
                and sorted_workouts[i].intensity == "hard"
                and (sorted_workouts[i].scheduled_date - sorted_workouts[i - 1].scheduled_date).days == 1
            ):
                errors.append(
                    f"Week {week.week_number}: consecutive hard sessions on "
                    f"{sorted_workouts[i - 1].scheduled_date} and {sorted_workouts[i].scheduled_date}."
                )

        # Check preferred rest days
        if rest_day_set:
            for w in week.workouts:
                day_name = w.scheduled_date.strftime("%A").lower()
                if day_name in rest_day_set and w.workout_type != "rest":
                    errors.append(
                        f"Week {week.week_number}: workout scheduled on preferred rest day {day_name}."
                    )

        # Check week-over-week volume jump (<= 15% unless coming off a recovery week)
        if (
            prev_week_km is not None
            and prev_week_km > 0
            and not prev_was_recovery
            and week.target_distance_km > prev_week_km * 1.15 + 0.5
        ):
            errors.append(
                f"Week {week.week_number}: volume jump from {prev_week_km:.1f} km to "
                f"{week.target_distance_km:.1f} km exceeds 15%."
            )

        prev_week_km = week.target_distance_km
        prev_was_recovery = week.phase == "recovery"

    # Taper check for multi-week plans
    if len(plan.weeks) >= 3 and plan.weeks[-1].target_distance_km >= peak_km:
        errors.append("Final taper week must have lower volume than peak week.")

    if errors:
        raise PlanValidationError(errors)

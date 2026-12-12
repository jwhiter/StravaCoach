from datetime import date

from sqlalchemy.orm import Session

from app.models.coaching import WorkoutMatch
from app.models.strava import Activity
from app.models.training_plan import Workout
from app.services.performance_service import RUNNING_TYPES


def match_workouts_to_activities(
    db: Session,
    user_id: int,
    plan_id: int,
    today: date | None = None,
) -> list[WorkoutMatch]:
    """Deterministically match planned workouts in a plan to Strava activities."""
    ref_today = today or date.today()
    workouts = (
        db.query(Workout)
        .filter(Workout.plan_id == plan_id, Workout.user_id == user_id)
        .order_by(Workout.scheduled_date.asc())
        .all()
    )
    activities = (
        db.query(Activity)
        .filter(Activity.user_id == user_id)
        .order_by(Activity.start_date.asc())
        .all()
    )

    activities_by_date: dict[date, list[Activity]] = {}
    for act in activities:
        if act.activity_type in RUNNING_TYPES:
            activities_by_date.setdefault(act.start_date.date(), []).append(act)

    used_activity_ids: set[int] = set()
    results: list[WorkoutMatch] = []

    for w in workouts:
        if w.workout_type == "rest":
            continue

        existing = db.query(WorkoutMatch).filter(WorkoutMatch.workout_id == w.id).first()
        candidates = [
            a for a in activities_by_date.get(w.scheduled_date, []) if a.id not in used_activity_ids
        ]

        matched_act: Activity | None = None
        ratio: float | None = None
        status_str = "unmatched"
        notes = None

        if candidates:
            target_m = (w.target_distance_km or 0.0) * 1000.0
            if target_m > 0:
                matched_act = min(candidates, key=lambda a: abs(a.distance_meters - target_m))
                ratio = round(matched_act.distance_meters / target_m, 2)
                if 0.80 <= ratio <= 1.25:
                    status_str = "completed"
                else:
                    status_str = "partial"
                notes = f"Matched {matched_act.name} ({ratio:.0%} of target distance)."
            else:
                matched_act = candidates[0]
                status_str = "completed"
                notes = f"Matched {matched_act.name}."
            used_activity_ids.add(matched_act.id)
            w.status = "completed" if status_str == "completed" else w.status
        elif w.scheduled_date < ref_today:
            status_str = "missed"
            notes = "No matching running activity recorded on scheduled date."

        if existing is None:
            existing = WorkoutMatch(
                user_id=user_id,
                workout_id=w.id,
                activity_id=matched_act.id if matched_act else None,
                match_status=status_str,
                distance_ratio=ratio,
                notes=notes,
            )
            db.add(existing)
        else:
            existing.activity_id = matched_act.id if matched_act else None
            existing.match_status = status_str
            existing.distance_ratio = ratio
            existing.notes = notes
        results.append(existing)

    db.commit()
    for r in results:
        db.refresh(r)
    return results

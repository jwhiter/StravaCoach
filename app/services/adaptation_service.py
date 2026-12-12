from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.models.coaching import PlanAdaptation, WorkoutMatch
from app.models.training_plan import TrainingPlan, Workout


def evaluate_plan_adaptation(
    db: Session,
    user_id: int,
    plan_id: int,
    today: date | None = None,
) -> PlanAdaptation:
    """Deterministically evaluate adherence and propose a safe adaptation."""
    ref_today = today or date.today()
    workouts = (
        db.query(Workout)
        .filter(
            Workout.plan_id == plan_id,
            Workout.user_id == user_id,
            Workout.scheduled_date <= ref_today,
            Workout.workout_type != "rest",
        )
        .all()
    )
    matches = (
        db.query(WorkoutMatch)
        .filter(
            WorkoutMatch.user_id == user_id,
            WorkoutMatch.workout_id.in_([w.id for w in workouts]),
        )
        .all()
    )
    missed = [m for m in matches if m.match_status == "missed"]
    partial = [m for m in matches if m.match_status == "partial"]

    if len(missed) >= 3:
        rec_type = "reassess_plan"
        reason = f"{len(missed)} missed workouts detected; recommend reassessing plan volume."
        changes = {"missed_count": len(missed), "action": "reduce_upcoming_week_volume_by_15_pct"}
    elif len(missed) >= 1 or len(partial) >= 2:
        rec_type = "reduce_load"
        reason = (
            f"{len(missed)} missed and {len(partial)} partial workouts; "
            "reduce next hard session to easy/recovery without cramming missed volume."
        )
        changes = {"missed_count": len(missed), "partial_count": len(partial), "action": "convert_next_hard_to_easy"}
    else:
        rec_type = "keep_unchanged"
        reason = "Training adherence is on track."
        changes = {"missed_count": 0, "action": "none"}

    adaptation = PlanAdaptation(
        user_id=user_id,
        plan_id=plan_id,
        recommendation_type=rec_type,
        reason=reason,
        proposed_changes=changes,
        status="pending",
    )
    db.add(adaptation)
    db.commit()
    db.refresh(adaptation)
    return adaptation


def apply_adaptation_decision(
    db: Session,
    user_id: int,
    adaptation_id: int,
    decision: str,
) -> PlanAdaptation | None:
    """Accept or reject a pending PlanAdaptation, preserving completed workouts."""
    adaptation = (
        db.query(PlanAdaptation)
        .filter(PlanAdaptation.id == adaptation_id, PlanAdaptation.user_id == user_id)
        .first()
    )
    if adaptation is None:
        return None

    adaptation.resolved_at = datetime.now(UTC)
    if decision == "reject":
        adaptation.status = "rejected"
        db.commit()
        db.refresh(adaptation)
        return adaptation

    adaptation.status = "accepted"
    plan = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.id == adaptation.plan_id, TrainingPlan.user_id == user_id)
        .first()
    )
    if plan is not None and adaptation.recommendation_type == "reduce_load":
        next_hard = (
            db.query(Workout)
            .filter(
                Workout.plan_id == plan.id,
                Workout.user_id == user_id,
                Workout.status == "planned",
                Workout.intensity == "hard",
            )
            .order_by(Workout.scheduled_date.asc())
            .first()
        )
        if next_hard is not None:
            next_hard.workout_type = "easy"
            next_hard.intensity = "easy"
            next_hard.title = "Easy Run (Adapted)"
            next_hard.status = "modified"
        plan.modification_reason = adaptation.reason

    db.commit()
    db.refresh(adaptation)
    return adaptation

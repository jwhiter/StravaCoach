from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.athlete import AthleteProfile
from app.models.coaching import PlanAdaptation, WorkoutMatch
from app.models.race import Race
from app.models.strava import Activity
from app.models.training_plan import TrainingPlan, TrainingWeek, Workout
from app.models.user import User
from app.schemas.training_plan import (
    TrainingPlanGenerateRequest,
    TrainingPlanResponse,
    WorkoutResponse,
    WorkoutUpdate,
)
from app.services.performance_service import analyze_performance
from app.services.plan_generator import generate_training_plan
from app.services.plan_validator import PlanValidationError

router = APIRouter(prefix="/api/v1/training-plans", tags=["training-plans"])


def _delete_plan_rows(db: Session, plans: list[TrainingPlan]) -> None:
    """Physically delete plans and all rows that depend on them."""
    plan_ids = [plan.id for plan in plans]
    if not plan_ids:
        return
    workout_ids = [row[0] for row in db.query(Workout.id).filter(Workout.plan_id.in_(plan_ids)).all()]
    db.query(PlanAdaptation).filter(PlanAdaptation.plan_id.in_(plan_ids)).delete(synchronize_session=False)
    if workout_ids:
        db.query(WorkoutMatch).filter(WorkoutMatch.workout_id.in_(workout_ids)).delete(synchronize_session=False)
    db.query(Workout).filter(Workout.plan_id.in_(plan_ids)).delete(synchronize_session=False)
    db.query(TrainingWeek).filter(TrainingWeek.plan_id.in_(plan_ids)).delete(synchronize_session=False)
    db.query(TrainingPlan).filter(TrainingPlan.id.in_(plan_ids)).delete(synchronize_session=False)


@router.post("/generate", response_model=TrainingPlanResponse, status_code=status.HTTP_201_CREATED)
def create_training_plan(
    payload: TrainingPlanGenerateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrainingPlan:
    """Generate, validate, and persist a periodized training plan for a target race."""
    race = db.query(Race).filter(Race.id == payload.race_id, Race.user_id == current_user.id).first()
    if race is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Race not found")

    profile = db.query(AthleteProfile).filter(AthleteProfile.user_id == current_user.id).first()
    activities = db.query(Activity).filter(Activity.user_id == current_user.id).all()
    perf = analyze_performance(activities=activities, window_days=90)

    latest = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.user_id == current_user.id, TrainingPlan.race_id == race.id)
        .order_by(TrainingPlan.version.desc())
        .first()
    )
    existing_plans = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.user_id == current_user.id, TrainingPlan.race_id == race.id)
        .all()
    )
    obsolete_plans = [p for p in existing_plans if latest is not None and p.id != latest.id]
    next_version = (latest.version + 1) if latest else 1

    try:
        plan = generate_training_plan(
            user_id=current_user.id,
            race=race,
            profile=profile,
            perf=perf,
            start_date=payload.start_date,
            version=next_version,
            run_days_per_week=payload.run_days_per_week,
            include_strength=payload.include_strength,
        )
    except (ValueError, PlanValidationError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    weeks = list(plan.weeks)
    plan.weeks = []
    try:
        if latest is not None:
            response.status_code = status.HTTP_200_OK
            _delete_plan_rows(db, obsolete_plans)
            workout_ids = [workout.id for week in latest.weeks for workout in week.workouts]
            if workout_ids:
                db.query(WorkoutMatch).filter(WorkoutMatch.workout_id.in_(workout_ids)).delete(
                    synchronize_session=False
                )
            latest.weeks = []
            db.flush()  # Remove the old generated schedule before replacing it.
            latest.version = plan.version
            latest.status = "active"
            latest.start_date = plan.start_date
            latest.end_date = plan.end_date
            latest.total_weeks = plan.total_weeks
            latest.realism_assessment = plan.realism_assessment
            latest.modification_reason = "Plan regenerated from current race goal and fitness data."
            persisted_plan = latest
        else:
            persisted_plan = plan
            db.add(persisted_plan)
            db.flush()  # Persist plan first to obtain its generated ID.

        for week in weeks:
            week.plan_id = persisted_plan.id
            for workout in week.workouts:
                workout.plan_id = persisted_plan.id
            week.plan = persisted_plan
        persisted_plan.weeks = weeks
        db.commit()
        db.refresh(persisted_plan)
    except Exception:
        db.rollback()
        raise
    return persisted_plan


@router.get("", response_model=list[TrainingPlanResponse])
def list_training_plans(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TrainingPlan]:
    """List all training plans for the authenticated user."""
    return (
        db.query(TrainingPlan)
        .filter(TrainingPlan.user_id == current_user.id)
        .order_by(TrainingPlan.created_at.desc())
        .all()
    )


@router.get("/{plan_id}", response_model=TrainingPlanResponse)
def get_training_plan(
    plan_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrainingPlan:
    """Retrieve a specific training plan owned by the authenticated user."""
    plan = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.id == plan_id, TrainingPlan.user_id == current_user.id)
        .first()
    )
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training plan not found")
    return plan


@router.post("/{plan_id}/cancel", response_model=TrainingPlanResponse)
def cancel_training_plan(
    plan_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrainingPlan:
    """Cancel an active training plan."""
    plan = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.id == plan_id, TrainingPlan.user_id == current_user.id)
        .first()
    )
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training plan not found")

    plan.status = "cancelled"
    plan.modification_reason = "Cancelled by user"
    db.commit()
    db.refresh(plan)
    return plan


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_training_plan(
    plan_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Permanently remove a training plan owned by the authenticated user."""
    plan = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.id == plan_id, TrainingPlan.user_id == current_user.id)
        .first()
    )
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training plan not found")

    plans_for_race = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.user_id == current_user.id, TrainingPlan.race_id == plan.race_id)
        .all()
    )
    _delete_plan_rows(db, plans_for_race)
    db.commit()


@router.patch("/workouts/{workout_id}", response_model=WorkoutResponse)
def update_workout(
    workout_id: int,
    payload: WorkoutUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Workout:
    """Update a planned workout's status, date, or details."""
    workout = (
        db.query(Workout)
        .filter(Workout.id == workout_id, Workout.user_id == current_user.id)
        .first()
    )
    if workout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found")

    for field, value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(workout, field, value)

    if payload.status == "completed":
        workout.completed_at = workout.completed_at or datetime.now(UTC)
    elif payload.status == "planned":
        workout.completed_at = None

    db.commit()
    db.refresh(workout)
    return workout

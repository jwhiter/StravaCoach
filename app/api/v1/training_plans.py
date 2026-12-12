from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.athlete import AthleteProfile
from app.models.race import Race
from app.models.strava import Activity
from app.models.training_plan import TrainingPlan, Workout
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


@router.post("/generate", response_model=TrainingPlanResponse, status_code=status.HTTP_201_CREATED)
def create_training_plan(
    payload: TrainingPlanGenerateRequest,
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
    next_version = (latest.version + 1) if latest else 1

    try:
        plan = generate_training_plan(
            user_id=current_user.id,
            race=race,
            profile=profile,
            perf=perf,
            start_date=payload.start_date,
            version=next_version,
        )
    except (ValueError, PlanValidationError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    weeks = list(plan.weeks)
    plan.weeks = []
    try:
        db.add(plan)
        db.flush()  # Persist TrainingPlan first to obtain its generated plan.id
        for week in weeks:
            week.plan_id = plan.id
            for workout in week.workouts:
                workout.plan_id = plan.id
        plan.weeks = weeks
        db.commit()
        db.refresh(plan)
    except Exception:
        db.rollback()
        raise
    return plan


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

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(workout, field, value)

    if payload.status == "completed" and workout.completed_at is None:
        workout.completed_at = datetime.now(UTC)

    db.commit()
    db.refresh(workout)
    return workout

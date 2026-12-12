from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.provider import generate_coach_response
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.athlete import AthleteProfile
from app.models.coaching import CoachConversation, CoachMessage, WorkoutMatch
from app.models.race import Race
from app.models.strava import Activity
from app.models.training_plan import TrainingPlan
from app.models.user import User
from app.schemas.coaching import (
    AdaptationDecisionRequest,
    CoachChatRequest,
    CoachMessageResponse,
    ConversationResponse,
    PlanAdaptationResponse,
    WorkoutMatchResponse,
)
from app.services.adaptation_service import (
    apply_adaptation_decision,
    evaluate_plan_adaptation,
)
from app.services.matching_service import match_workouts_to_activities
from app.services.performance_service import analyze_performance

router = APIRouter(prefix="/api/v1/coach", tags=["coach"])


@router.post("/chat", response_model=CoachMessageResponse)
def coach_chat(
    payload: CoachChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CoachMessage:
    """Send a message to the AI running coach with grounded athlete context."""
    if payload.conversation_id is not None:
        conv = (
            db.query(CoachConversation)
            .filter(
                CoachConversation.id == payload.conversation_id,
                CoachConversation.user_id == current_user.id,
            )
            .first()
        )
        if conv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
            )
    else:
        conv = CoachConversation(user_id=current_user.id, title=payload.message[:60])
        db.add(conv)
        db.flush()

    user_msg = CoachMessage(conversation_id=conv.id, role="user", content=payload.message)
    db.add(user_msg)

    activities = db.query(Activity).filter(Activity.user_id == current_user.id).all()
    perf = analyze_performance(activities=activities, window_days=90)
    profile = db.query(AthleteProfile).filter(AthleteProfile.user_id == current_user.id).first()
    races = db.query(Race).filter(Race.user_id == current_user.id).all()

    context = {
        "performance": {
            "total_runs": perf.total_runs,
            "average_weekly_km": perf.average_weekly_km,
            "threshold_pace": perf.threshold_pace.model_dump(),
        },
        "profile": {
            "experience_level": profile.experience_level if profile else None,
            "limitations": profile.limitations if profile else None,
        },
        "races": [{"name": r.name, "race_type": r.race_type, "race_date": str(r.race_date)} for r in races],
    }

    history = [{"role": m.role, "content": m.content} for m in conv.messages]
    structured = generate_coach_response(payload.message, context=context, history=history)

    assistant_msg = CoachMessage(
        conversation_id=conv.id,
        role="assistant",
        content=structured.answer,
        structured_data=structured.model_dump(),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)
    return assistant_msg


@router.get("/conversations", response_model=list[ConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CoachConversation]:
    """List coaching conversations for the authenticated user."""
    return (
        db.query(CoachConversation)
        .filter(CoachConversation.user_id == current_user.id)
        .order_by(CoachConversation.updated_at.desc())
        .all()
    )


@router.post("/plans/{plan_id}/match", response_model=list[WorkoutMatchResponse])
def match_plan_workouts(
    plan_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WorkoutMatch]:
    """Match planned workouts against synchronized Strava activities."""
    plan = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.id == plan_id, TrainingPlan.user_id == current_user.id)
        .first()
    )
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training plan not found")
    return match_workouts_to_activities(db, user_id=current_user.id, plan_id=plan.id)


@router.post("/plans/{plan_id}/adapt", response_model=PlanAdaptationResponse)
def evaluate_adaptation(
    plan_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlanAdaptationResponse:
    """Evaluate adherence and generate a pending adaptation recommendation."""
    plan = (
        db.query(TrainingPlan)
        .filter(TrainingPlan.id == plan_id, TrainingPlan.user_id == current_user.id)
        .first()
    )
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training plan not found")
    return evaluate_plan_adaptation(db, user_id=current_user.id, plan_id=plan.id)


@router.post("/adaptations/{adaptation_id}/decision", response_model=PlanAdaptationResponse)
def decide_adaptation(
    adaptation_id: int,
    payload: AdaptationDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlanAdaptationResponse:
    """Accept or reject a pending plan adaptation."""
    adaptation = apply_adaptation_decision(
        db,
        user_id=current_user.id,
        adaptation_id=adaptation_id,
        decision=payload.decision,
    )
    if adaptation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Adaptation not found")
    return adaptation

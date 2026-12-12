from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.athlete import AthleteProfile
from app.models.user import User
from app.schemas.athlete import AthleteProfileResponse, AthleteProfileUpdate

router = APIRouter(prefix="/api/v1/athlete", tags=["athlete"])


@router.get("/profile", response_model=AthleteProfileResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AthleteProfile:
    """Return the authenticated user's athlete profile."""
    profile = db.query(AthleteProfile).filter(AthleteProfile.user_id == current_user.id).first()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Athlete profile not found",
        )
    return profile


@router.put("/profile", response_model=AthleteProfileResponse)
def update_profile(
    payload: AthleteProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AthleteProfile:
    """Update the authenticated user's athlete profile."""
    profile = db.query(AthleteProfile).filter(AthleteProfile.user_id == current_user.id).first()
    if profile is None:
        profile = AthleteProfile(user_id=current_user.id)
        db.add(profile)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    db.commit()
    db.refresh(profile)
    return profile

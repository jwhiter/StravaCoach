from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.race import Race
from app.models.user import User
from app.schemas.race import RaceCreate, RaceResponse, RaceUpdate
from app.services.race_service import assess_race_preparation

router = APIRouter(prefix="/api/v1/races", tags=["races"])


def _to_response(race: Race) -> RaceResponse:
    days_until, weeks_until, is_sufficient, note = assess_race_preparation(
        race.race_date, race.race_type
    )
    return RaceResponse(
        id=race.id,
        user_id=race.user_id,
        name=race.name,
        distance_meters=race.distance_meters,
        race_date=race.race_date,
        location=race.location,
        elevation_gain_m=race.elevation_gain_m,
        race_type=race.race_type,
        target_time_seconds=race.target_time_seconds,
        priority=race.priority,
        days_until_race=days_until,
        weeks_until_race=weeks_until,
        is_preparation_sufficient=is_sufficient,
        preparation_assessment=note,
        created_at=race.created_at,
        updated_at=race.updated_at,
    )


@router.post("", response_model=RaceResponse, status_code=status.HTTP_201_CREATED)
def create_race(
    payload: RaceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RaceResponse:
    """Create a target race for the authenticated user."""
    race = Race(user_id=current_user.id, **payload.model_dump())
    db.add(race)
    db.commit()
    db.refresh(race)
    return _to_response(race)


@router.get("", response_model=list[RaceResponse])
def list_races(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RaceResponse]:
    """List all target races for the authenticated user ordered by date."""
    races = (
        db.query(Race)
        .filter(Race.user_id == current_user.id)
        .order_by(Race.race_date.asc())
        .all()
    )
    return [_to_response(r) for r in races]


@router.get("/{race_id}", response_model=RaceResponse)
def get_race(
    race_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RaceResponse:
    """Get a specific target race owned by the authenticated user."""
    race = db.query(Race).filter(Race.id == race_id, Race.user_id == current_user.id).first()
    if race is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Race not found")
    return _to_response(race)


@router.put("/{race_id}", response_model=RaceResponse)
def update_race(
    race_id: int,
    payload: RaceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RaceResponse:
    """Update a target race owned by the authenticated user."""
    race = db.query(Race).filter(Race.id == race_id, Race.user_id == current_user.id).first()
    if race is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Race not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(race, field, value)

    db.commit()
    db.refresh(race)
    return _to_response(race)


@router.delete("/{race_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_race(
    race_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a target race owned by the authenticated user."""
    race = db.query(Race).filter(Race.id == race_id, Race.user_id == current_user.id).first()
    if race is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Race not found")

    db.delete(race)
    db.commit()

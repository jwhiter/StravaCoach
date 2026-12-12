from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, decode_access_token
from app.models.strava import Activity, StravaConnection
from app.models.user import User
from app.schemas.strava import (
    ActivityResponse,
    StravaAuthUrlResponse,
    StravaConnectionStatus,
    StravaSyncResponse,
)
from app.services.strava_service import (
    StravaAPIError,
    build_authorize_url,
    exchange_code_for_tokens,
    sync_activities,
    upsert_connection,
)

router = APIRouter(prefix="/api/v1/strava", tags=["strava"])


@router.get("/connect", response_model=StravaAuthUrlResponse)
def strava_connect(current_user: User = Depends(get_current_user)) -> StravaAuthUrlResponse:
    """Return the Strava OAuth2 authorization URL for the authenticated user."""
    state = create_access_token(subject=f"strava:{current_user.id}")
    return StravaAuthUrlResponse(authorize_url=build_authorize_url(state=state))


@router.get("/callback", response_model=StravaConnectionStatus)
def strava_callback(
    code: str = Query(...),
    state: str = Query(...),
    scope: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> StravaConnectionStatus:
    """Handle Strava OAuth2 callback and persist tokens for the user."""
    subject = decode_access_token(state)
    if not subject or not subject.startswith("strava:"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth state",
        )
    user_id = int(subject.split(":", 1)[1])

    try:
        token_payload = exchange_code_for_tokens(code)
    except StravaAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    conn = upsert_connection(db, user_id=user_id, token_payload=token_payload, scope=scope)
    return StravaConnectionStatus(
        connected=True,
        strava_athlete_id=conn.strava_athlete_id,
        scope=conn.scope,
        last_synced_at=conn.last_synced_at,
        sync_status=conn.sync_status,
        last_sync_error=conn.last_sync_error,
    )


@router.get("/status", response_model=StravaConnectionStatus)
def strava_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StravaConnectionStatus:
    """Return the authenticated user's Strava connection and sync status."""
    conn = db.query(StravaConnection).filter(StravaConnection.user_id == current_user.id).first()
    if conn is None:
        return StravaConnectionStatus(connected=False)

    return StravaConnectionStatus(
        connected=True,
        strava_athlete_id=conn.strava_athlete_id,
        scope=conn.scope,
        last_synced_at=conn.last_synced_at,
        sync_status=conn.sync_status,
        last_sync_error=conn.last_sync_error,
    )


@router.post("/sync", response_model=StravaSyncResponse)
def strava_sync(
    full_history: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StravaSyncResponse:
    """Synchronize Strava activities for the authenticated user."""
    conn = db.query(StravaConnection).filter(StravaConnection.user_id == current_user.id).first()
    if conn is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Strava account is not connected",
        )

    try:
        imported, updated = sync_activities(db, conn=conn, full_history=full_history)
    except StravaAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return StravaSyncResponse(
        imported_count=imported,
        updated_count=updated,
        sync_status=conn.sync_status,
        last_synced_at=conn.last_synced_at,
    )


@router.get("/activities", response_model=list[ActivityResponse])
def list_activities(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Activity]:
    """List normalized Strava activities for the authenticated user."""
    return (
        db.query(Activity)
        .filter(Activity.user_id == current_user.id)
        .order_by(Activity.start_date.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

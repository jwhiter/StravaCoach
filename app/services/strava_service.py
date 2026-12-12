from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.strava import Activity, StravaConnection

STRAVA_AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"
STRAVA_API_BASE = "https://www.strava.com/api/v3"


class StravaAPIError(Exception):
    """Raised when Strava API returns an error or rate limit."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def build_authorize_url(state: str) -> str:
    """Build the Strava OAuth2 authorization URL."""
    settings = get_settings()
    params = {
        "client_id": settings.strava_client_id,
        "redirect_uri": settings.strava_redirect_uri,
        "response_type": "code",
        "approval_prompt": "auto",
        "scope": "read,activity:read_all",
        "state": state,
    }
    return f"{STRAVA_AUTHORIZE_URL}?{urlencode(params)}"


def exchange_code_for_tokens(code: str) -> dict[str, Any]:
    """Exchange an OAuth2 authorization code for Strava tokens."""
    settings = get_settings()
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            STRAVA_TOKEN_URL,
            data={
                "client_id": settings.strava_client_id,
                "client_secret": settings.strava_client_secret,
                "code": code,
                "grant_type": "authorization_code",
            },
        )
    if resp.status_code != 200:
        raise StravaAPIError("Failed to exchange Strava authorization code", resp.status_code)
    return resp.json()


def upsert_connection(
    db: Session,
    user_id: int,
    token_payload: dict[str, Any],
    scope: str | None = None,
) -> StravaConnection:
    """Create or update a user's StravaConnection from a token response."""
    athlete_id = int(token_payload["athlete"]["id"])
    expires_at = datetime.fromtimestamp(int(token_payload["expires_at"]), tz=UTC)

    conn = db.query(StravaConnection).filter(StravaConnection.user_id == user_id).first()
    if conn is None:
        conn = StravaConnection(
            user_id=user_id,
            strava_athlete_id=athlete_id,
            access_token=token_payload["access_token"],
            refresh_token=token_payload["refresh_token"],
            expires_at=expires_at,
            scope=scope,
            sync_status="idle",
        )
        db.add(conn)
    else:
        conn.strava_athlete_id = athlete_id
        conn.access_token = token_payload["access_token"]
        conn.refresh_token = token_payload["refresh_token"]
        conn.expires_at = expires_at
        if scope is not None:
            conn.scope = scope
        conn.last_sync_error = None

    db.commit()
    db.refresh(conn)
    return conn


def ensure_valid_access_token(db: Session, conn: StravaConnection) -> str:
    """Return a valid access token, refreshing it automatically if expired or near expiry."""
    now = datetime.now(UTC)
    expires_at = (
        conn.expires_at.replace(tzinfo=UTC) if conn.expires_at.tzinfo is None else conn.expires_at
    )
    if expires_at > now + timedelta(seconds=60):
        return conn.access_token

    settings = get_settings()
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            STRAVA_TOKEN_URL,
            data={
                "client_id": settings.strava_client_id,
                "client_secret": settings.strava_client_secret,
                "grant_type": "refresh_token",
                "refresh_token": conn.refresh_token,
            },
        )
    if resp.status_code != 200:
        raise StravaAPIError("Failed to refresh Strava access token", resp.status_code)

    payload = resp.json()
    conn.access_token = payload["access_token"]
    conn.refresh_token = payload["refresh_token"]
    conn.expires_at = datetime.fromtimestamp(int(payload["expires_at"]), tz=UTC)
    db.commit()
    db.refresh(conn)
    return conn.access_token


def _upsert_activity(db: Session, user_id: int, raw: dict[str, Any]) -> bool:
    """Insert or update a normalized Activity. Returns True if newly created."""
    strava_id = int(raw["id"])
    existing = (
        db.query(Activity)
        .filter(Activity.strava_activity_id == strava_id)
        .first()
    )
    start_date = datetime.fromisoformat(raw["start_date"].replace("Z", "+00:00"))

    fields = {
        "name": raw.get("name", "Untitled Activity"),
        "activity_type": raw.get("sport_type") or raw.get("type", "Run"),
        "start_date": start_date,
        "distance_meters": float(raw.get("distance", 0.0)),
        "moving_time_seconds": int(raw.get("moving_time", 0)),
        "elapsed_time_seconds": int(raw.get("elapsed_time", 0)),
        "total_elevation_gain_m": raw.get("total_elevation_gain"),
        "average_speed_mps": raw.get("average_speed"),
        "max_speed_mps": raw.get("max_speed"),
        "average_heartrate": raw.get("average_heartrate"),
        "max_heartrate": raw.get("max_heartrate"),
        "suffer_score": raw.get("suffer_score"),
        "raw_payload": raw,
    }

    if existing is None:
        activity = Activity(user_id=user_id, strava_activity_id=strava_id, **fields)
        db.add(activity)
        return True

    for key, value in fields.items():
        setattr(existing, key, value)
    return False


def sync_activities(
    db: Session,
    conn: StravaConnection,
    full_history: bool = False,
    per_page: int = 100,
) -> tuple[int, int]:
    """Synchronize Strava activities incrementally or for full history.

    Returns (imported_count, updated_count).
    """
    conn.sync_status = "syncing"
    conn.last_sync_error = None
    db.commit()

    imported = 0
    updated = 0
    try:
        access_token = ensure_valid_access_token(db, conn)
        params: dict[str, Any] = {"per_page": per_page, "page": 1}
        if not full_history and conn.last_synced_at is not None:
            last_sync = (
                conn.last_synced_at.replace(tzinfo=UTC)
                if conn.last_synced_at.tzinfo is None
                else conn.last_synced_at
            )
            params["after"] = int(last_sync.timestamp())

        with httpx.Client(timeout=20.0) as client:
            while True:
                resp = client.get(
                    f"{STRAVA_API_BASE}/athlete/activities",
                    headers={"Authorization": f"Bearer {access_token}"},
                    params=params,
                )
                if resp.status_code == 429:
                    raise StravaAPIError("Strava API rate limit exceeded", 429)
                if resp.status_code != 200:
                    raise StravaAPIError(
                        f"Strava API error ({resp.status_code})", resp.status_code
                    )

                batch = resp.json()
                if not batch:
                    break

                for raw in batch:
                    if _upsert_activity(db, conn.user_id, raw):
                        imported += 1
                    else:
                        updated += 1

                if len(batch) < per_page:
                    break
                params["page"] += 1

        conn.sync_status = "idle"
        conn.last_synced_at = datetime.now(UTC)
        db.commit()
        return imported, updated
    except Exception as exc:
        conn.sync_status = "error"
        conn.last_sync_error = str(exc)
        db.commit()
        raise

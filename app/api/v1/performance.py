from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.strava import Activity
from app.models.user import User
from app.schemas.performance import PerformanceAnalysisResponse, YearOverYearResponse
from app.services.performance_service import analyze_performance, compute_year_over_year

router = APIRouter(prefix="/api/v1/performance", tags=["performance"])


@router.get("/summary", response_model=PerformanceAnalysisResponse)
def get_performance_summary(
    days: int = Query(default=90, ge=7, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PerformanceAnalysisResponse:
    """Return deterministic performance analysis for the authenticated user."""
    activities = (
        db.query(Activity)
        .filter(Activity.user_id == current_user.id)
        .order_by(Activity.start_date.asc())
        .all()
    )
    return analyze_performance(activities=activities, window_days=days)


@router.get("/yoy", response_model=YearOverYearResponse)
def get_year_over_year(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year),
    compare_year: int | None = Query(default=None),
    ytd: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> YearOverYearResponse:
    """Return year-over-year running comparison for the authenticated user."""
    activities = (
        db.query(Activity)
        .filter(Activity.user_id == current_user.id)
        .order_by(Activity.start_date.asc())
        .all()
    )
    cmp_year = compare_year if compare_year is not None else year - 1
    return compute_year_over_year(
        activities=activities,
        year=year,
        compare_year=cmp_year,
        ytd=ytd,
    )

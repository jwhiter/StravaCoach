from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.strava import CsvImportSummary
from app.services.csv_import_service import import_strava_csv

router = APIRouter(prefix="/api/v1/activities", tags=["activities"])


@router.post("/import", response_model=CsvImportSummary)
async def import_activities_csv(
    file: UploadFile = File(...),
    overwrite: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CsvImportSummary:
    """Import activities from a Strava activities.csv export."""
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please upload a .csv file",
        )
    raw_bytes = await file.read()
    try:
        csv_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must be UTF-8 encoded",
        ) from exc

    return import_strava_csv(db=db, user_id=current_user.id, csv_text=csv_text, overwrite=overwrite)

import csv
import io
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.strava import Activity
from app.schemas.strava import CsvImportSummary


def _parse_float(val: str | None) -> float | None:
    if val is None or val.strip() == "":
        return None
    return float(val.replace(",", "").strip())


def _parse_int(val: str | None) -> int | None:
    f = _parse_float(val)
    return int(round(f)) if f is not None else None


def _parse_strava_date(val: str | None) -> datetime:
    if not val or not val.strip():
        raise ValueError("Missing Activity Date")
    text = val.strip()
    for fmt in ("%b %d, %Y, %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def import_strava_csv(
    db: Session,
    user_id: int,
    csv_text: str,
    overwrite: bool = False,
) -> CsvImportSummary:
    """Import activities from a Strava activities.csv export."""
    reader = csv.DictReader(io.StringIO(csv_text))
    imported = 0
    skipped = 0
    failed = 0
    errors: list[str] = []

    for idx, row in enumerate(reader, start=2):
        try:
            raw_id = row.get("Activity ID")
            if not raw_id or not raw_id.strip():
                raise ValueError("Missing Activity ID")
            strava_id = int(raw_id.strip())

            existing = (
                db.query(Activity)
                .filter(Activity.strava_activity_id == strava_id)
                .first()
            )
            if existing is not None and not overwrite and existing.distance_meters <= 500_000:
                skipped += 1
                continue

            start_date = _parse_strava_date(row.get("Activity Date"))
            name = (row.get("Activity Name") or "Untitled Activity").strip()
            activity_type = (row.get("Activity Type") or "Run").strip()

            dist_m = _parse_float(row.get("Distance"))
            if dist_m is None:
                raise ValueError("Missing Distance")
            distance_meters = round(dist_m, 2)

            moving_time = _parse_int(row.get("Moving Time"))
            if moving_time is None:
                raise ValueError("Missing Moving Time")
            elapsed_time = _parse_int(row.get("Elapsed Time")) or moving_time

            avg_speed = _parse_float(row.get("Average Speed"))
            if avg_speed is None and moving_time > 0:
                avg_speed = round(distance_meters / moving_time, 3)

            fields = {
                "name": name,
                "activity_type": activity_type,
                "start_date": start_date,
                "distance_meters": distance_meters,
                "moving_time_seconds": moving_time,
                "elapsed_time_seconds": elapsed_time,
                "total_elevation_gain_m": _parse_float(row.get("Elevation Gain")),
                "average_speed_mps": avg_speed,
                "average_heartrate": _parse_float(row.get("Average Heart Rate")),
                "max_heartrate": _parse_float(row.get("Max Heart Rate")),
                "raw_payload": dict(row),
            }
            if existing is not None:
                for k, v in fields.items():
                    setattr(existing, k, v)
            else:
                db.add(Activity(user_id=user_id, strava_activity_id=strava_id, **fields))
            imported += 1
        except Exception as exc:
            failed += 1
            if len(errors) < 10:
                errors.append(f"Row {idx}: {exc}")

    db.commit()
    return CsvImportSummary(
        imported_count=imported,
        skipped_count=skipped,
        failed_count=failed,
        errors=errors,
    )

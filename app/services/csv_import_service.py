import csv
import io
import re
import unicodedata
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.strava import Activity
from app.schemas.strava import CsvImportSummary


def _parse_float(val: str | None) -> float | None:
    if val is None or val.strip() == "":
        return None
    text = val.strip()
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    return float(text)


def _parse_int(val: str | None) -> int | None:
    f = _parse_float(val)
    return round(f) if f is not None else None


def _parse_strava_date(val: str | None) -> datetime:
    if not val or not val.strip():
        raise ValueError("Missing Activity Date")
    text = val.strip()
    for fmt in ("%b %d, %Y, %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    spanish_months = {
        "ene": "Jan", "feb": "Feb", "mar": "Mar", "abr": "Apr",
        "may": "May", "jun": "Jun", "jul": "Jul", "ago": "Aug",
        "sep": "Sep", "sept": "Sep", "oct": "Oct", "nov": "Nov", "dic": "Dec",
    }
    normalized = text.lower()
    for spanish, english in spanish_months.items():
        normalized = re.sub(rf"\b{spanish}\b", english, normalized)
    try:
        return datetime.strptime(normalized, "%d %b %Y, %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        pass
    return datetime.fromisoformat(text)


def _normalized_header(value: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char)
    ).strip()


def _normalize_activity_type(value: str | None) -> str:
    activity_type = (value or "Run").strip()
    normalized = _normalized_header(activity_type)
    localized_types = {
        "carrera": "Run",
        "carrera de trail": "TrailRun",
        "carrera virtual": "VirtualRun",
        "cinta": "Treadmill",
        "caminata": "Walk",
        "senderismo": "Hike",
        "bicicleta": "Ride",
        "natacion": "Swim",
        "entrenamiento": "Workout",
        "entrenamiento con pesas": "Weight Training",
    }
    return localized_types.get(normalized, activity_type)


def _prepare_rows(csv_text: str) -> tuple[list[str], list[dict[str, str | None]]]:
    """Read rows while preserving duplicate headers in localized Strava exports."""
    reader = csv.reader(io.StringIO(csv_text))
    headers = next(reader, [])
    normalized = [_normalized_header(header) for header in headers]
    is_spanish = "id de actividad" in normalized
    if not is_spanish:
        rows = [dict(zip(headers, values)) for values in reader]
        return headers, rows

    aliases = {
        "Activity ID": "id de actividad",
        "Activity Date": "fecha de la actividad",
        "Activity Name": "nombre de la actividad",
        "Activity Type": "tipo de actividad",
        "Moving Time": "tiempo en movimiento",
        "Distance": "distancia",
        "Elevation Gain": "desnivel positivo",
        "Average Speed": "velocidad promedio",
        "Average Heart Rate": "frecuencia cardiaca promedio",
        "Max Heart Rate": "frecuencia cardiaca maxima",
    }
    indexes: dict[str, int] = {}
    for target, source in aliases.items():
        matches = [i for i, header in enumerate(normalized) if header == source]
        if matches:
            indexes[target] = matches[-1] if target in {"Distance", "Elapsed Time"} else matches[0]
    rows = []
    for values in reader:
        row = {}
        for target, index in indexes.items():
            row[target] = values[index] if index < len(values) else None
        rows.append(row)
    return list(indexes), rows


def import_strava_csv(
    db: Session,
    user_id: int,
    csv_text: str,
    overwrite: bool = False,
) -> CsvImportSummary:
    """Import activities from a Strava activities.csv export."""
    _, rows = _prepare_rows(csv_text)
    imported = 0
    skipped = 0
    failed = 0
    errors: list[str] = []

    for idx, row in enumerate(rows, start=2):
        row_transaction = db.begin_nested()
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
            if existing is not None and existing.user_id != user_id:
                # The database uniquely identifies Strava activities globally.
                # Never overwrite another user's row, even when overwrite=True.
                skipped += 1
                row_transaction.commit()
                continue
            if existing is not None and not overwrite and existing.distance_meters <= 500_000:
                skipped += 1
                continue

            start_date = _parse_strava_date(row.get("Activity Date"))
            name = (row.get("Activity Name") or "Untitled Activity").strip()
            activity_type = _normalize_activity_type(row.get("Activity Type"))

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
            # Flush inside the row handler so database constraints are attributed
            # to this record and a failed INSERT does not poison later rows.
            db.flush()
            row_transaction.commit()
            imported += 1
        except Exception as exc:  # noqa: BLE001 - a bad CSV row must not abort the import
            if row_transaction.is_active:
                row_transaction.rollback()
            failed += 1
            if len(errors) < 10:
                errors.append(f"Row {idx} (Activity ID {row.get('Activity ID')!r}): {type(exc).__name__}: {exc}")

    db.commit()
    return CsvImportSummary(
        imported_count=imported,
        skipped_count=skipped,
        failed_count=failed,
        errors=errors,
    )

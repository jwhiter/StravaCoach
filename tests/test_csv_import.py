from sqlalchemy.orm import Session

from app.models.strava import Activity
from app.services.csv_import_service import import_strava_csv

SAMPLE_CSV = """Activity ID,Activity Date,Activity Name,Activity Type,Distance,Moving Time,Elapsed Time,Elevation Gain,Average Heart Rate,Max Heart Rate
1001,"Dec 10, 2026, 7:00:00 AM",Morning Run,Run,10500.0,3000,3050,65,150,172
1002,"Dec 11, 2026, 6:30:00 AM",Easy Jog,Run,5000.0,1800,1820,,135,
bad_id,"Dec 11, 2026, 6:30:00 AM",Broken Row,Run,5000.0,1800,1820,,,
"""


def test_import_strava_csv_and_skip_duplicates(db_session: Session) -> None:
    summary_1 = import_strava_csv(db_session, user_id=1, csv_text=SAMPLE_CSV)
    assert summary_1.imported_count == 2
    assert summary_1.skipped_count == 0
    assert summary_1.failed_count == 1

    acts = db_session.query(Activity).filter(Activity.user_id == 1).all()
    assert len(acts) == 2
    assert acts[0].distance_meters == 10500.0

    # Re-importing same CSV skips existing activities without overwriting
    summary_2 = import_strava_csv(db_session, user_id=1, csv_text=SAMPLE_CSV)
    assert summary_2.imported_count == 0
    assert summary_2.skipped_count == 2
    assert summary_2.failed_count == 1

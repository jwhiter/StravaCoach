from datetime import date, timedelta

import pytest

from app.models.athlete import AthleteProfile
from app.models.race import Race
from app.services.performance_service import analyze_performance
from app.services.plan_generator import generate_training_plan
from app.services.plan_validator import PlanValidationError, validate_training_plan
from app.schemas.training_plan import TrainingPlanGenerateRequest


def test_generate_request_needs_only_race_id() -> None:
    request = TrainingPlanGenerateRequest.model_validate({"race_id": 42})
    assert request.race_id == 42
    assert request.start_date is None


def test_generate_5k_plan_with_insufficient_strava_data() -> None:
    today = date.today()
    race = Race(
        id=1,
        user_id=1,
        name="Local 5K",
        distance_meters=5000,
        race_date=today + timedelta(days=42),
        race_type="5k",
        priority="A",
    )
    profile = AthleteProfile(
        user_id=1,
        weekly_availability_hours=4.0,
        preferred_rest_days=["Monday", "Friday"],
    )
    perf = analyze_performance([], window_days=90, today=today)
    plan = generate_training_plan(
        user_id=1,
        race=race,
        profile=profile,
        perf=perf,
        start_date=today,
    )
    assert plan.total_weeks == 6
    assert plan.weeks[-1].phase == "taper"
    # No threshold pace => target paces remain None
    for week in plan.weeks:
        for w in week.workouts:
            assert w.target_pace_min_sec_km is None


def test_validator_rejects_excessive_volume_jump() -> None:
    today = date.today()
    race = Race(
        id=1,
        user_id=1,
        name="Half Marathon",
        distance_meters=21097.5,
        race_date=today + timedelta(days=56),
        race_type="half_marathon",
        priority="A",
    )
    perf = analyze_performance([], window_days=90, today=today)
    plan = generate_training_plan(user_id=1, race=race, profile=None, perf=perf, start_date=today)
    # Artificially inflate week 2 target_distance_km to trigger >15% jump
    plan.weeks[1].target_distance_km = plan.weeks[0].target_distance_km * 1.5
    with pytest.raises(PlanValidationError):
        validate_training_plan(plan, race_date=race.race_date)

from datetime import date, timedelta

import pytest

from app.models.athlete import AthleteProfile
from app.models.race import Race
from app.schemas.training_plan import TrainingPlanGenerateRequest
from app.services.performance_service import analyze_performance
from app.services.plan_generator import _pace_targets, generate_training_plan
from app.services.plan_validator import PlanValidationError, validate_training_plan


def test_generate_request_needs_only_race_id() -> None:
    request = TrainingPlanGenerateRequest.model_validate({"race_id": 42})
    assert request.race_id == 42
    assert request.start_date is None


def test_long_run_pace_progresses_gradually_and_remains_slower_than_quality() -> None:
    base = _pace_targets(300, "long", phase="base")
    specific = _pace_targets(300, "long", phase="race_specific")
    quality = _pace_targets(300, "hard", phase="race_specific")
    assert base[0] > specific[0] > quality[0]
    assert base[1] > specific[1] > quality[1]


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


def test_plan_can_schedule_five_run_days_and_optional_strength() -> None:
    today = date.today()
    race = Race(
        id=1, user_id=1, name="City 10K", distance_meters=10000,
        race_date=today + timedelta(days=70), race_type="10k", priority="A",
    )
    perf = analyze_performance([], window_days=90, today=today)
    plan = generate_training_plan(
        user_id=1, race=race, profile=None, perf=perf, start_date=today,
        run_days_per_week=5, include_strength=True,
    )
    for week in plan.weeks:
        running_workouts = [w for w in week.workouts if w.workout_type not in {"rest", "strength"}]
        assert len(running_workouts) == week.target_sessions
        assert len(running_workouts) <= 5
        strength_days = {w.scheduled_date for w in week.workouts if w.workout_type == "strength"}
        easy_days = {w.scheduled_date for w in running_workouts if w.workout_type == "easy"}
        assert strength_days <= easy_days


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

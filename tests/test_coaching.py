from app.ai.provider import generate_coach_response
from app.schemas.coaching import CoachStructuredResponse


def test_coach_structured_fallback_without_api_key() -> None:
    resp = generate_coach_response(
        user_message="How is my fitness?",
        context={"performance": {"total_runs": 4, "average_weekly_km": 22.5}},
    )
    assert isinstance(resp, CoachStructuredResponse)
    assert "4 valid runs" in resp.answer
    assert len(resp.data_limitations) >= 1

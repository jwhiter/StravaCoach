import json
from typing import Any

import httpx

from app.ai.prompts import COACH_SYSTEM_PROMPT_V1
from app.core.config import get_settings
from app.schemas.coaching import CoachStructuredResponse


def generate_coach_response(
    user_message: str,
    context: dict[str, Any],
    history: list[dict[str, str]] | None = None,
) -> CoachStructuredResponse:
    """Call the configured LLM provider or fall back to a deterministic grounded response."""
    settings = get_settings()
    if not settings.llm_api_key:
        runs = context.get("performance", {}).get("total_runs", 0)
        avg_km = context.get("performance", {}).get("average_weekly_km", 0.0)
        return CoachStructuredResponse(
            answer=(
                f"Based on your recorded data ({runs} valid runs, {avg_km} km/week average), "
                "I can help explain your current fitness, workouts, and plan. "
                "(LLM_API_KEY is not configured; returning deterministic summary.)"
            ),
            key_observations=[
                f"Recorded runs in window: {runs}",
                f"Average weekly volume: {avg_km} km",
            ],
            data_limitations=["LLM provider API key is not configured in environment."],
            suggested_actions=["Configure LLM_API_KEY in .env for full conversational coaching."],
        )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": COACH_SYSTEM_PROMPT_V1},
        {"role": "system", "content": f"Athlete context JSON:\n{json.dumps(context, default=str)}"},
    ]
    if history:
        messages.extend(history[-6:])
    messages.append({"role": "user", "content": user_message})

    with httpx.Client(timeout=25.0) as client:
        resp = client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={
                "model": settings.llm_model,
                "messages": messages,
                "response_format": {"type": "json_object"},
                "temperature": 0.3,
            },
        )
    resp.raise_for_status()
    raw_content = resp.json()["choices"][0]["message"]["content"]
    return CoachStructuredResponse.model_validate_json(raw_content)

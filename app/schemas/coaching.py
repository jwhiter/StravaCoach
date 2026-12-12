from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CoachChatRequest(BaseModel):
    """User message sent to the AI running coach."""

    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: int | None = None
    plan_id: int | None = None


class CoachStructuredResponse(BaseModel):
    """Structured JSON output validated from the LLM or fallback coach."""

    answer: str
    key_observations: list[str] = []
    data_limitations: list[str] = []
    suggested_actions: list[str] = []


class CoachMessageResponse(BaseModel):
    """Public representation of a conversation message."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    structured_data: dict[str, Any] | None = None
    created_at: datetime


class ConversationResponse(BaseModel):
    """Public representation of a coaching conversation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[CoachMessageResponse] = []


class WorkoutMatchResponse(BaseModel):
    """Result of matching a planned workout to a Strava activity."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    workout_id: int
    activity_id: int | None
    match_status: str
    distance_ratio: float | None
    notes: str | None


class PlanAdaptationResponse(BaseModel):
    """Adaptive coaching recommendation and audit status."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    plan_id: int
    recommendation_type: str
    reason: str
    proposed_changes: dict[str, Any]
    status: str
    created_at: datetime
    resolved_at: datetime | None = None


class AdaptationDecisionRequest(BaseModel):
    """User confirmation to accept or reject a proposed plan adaptation."""

    decision: Literal["accept", "reject"]

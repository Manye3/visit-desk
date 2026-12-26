"""Shared vocabulary. Windows are discrete, non-overlapping and in India time."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


WINDOWS = {"09": "09:00–11:00", "11": "11:00–13:00",
           "14": "14:00–16:00", "16": "16:00–18:00"}
IST = timezone(timedelta(hours=5, minutes=30))
GREETING = "Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule."
REVIEW = {"review", "urgent", "no_answer", "opted_out", "held"}


class Conflict(Exception):
    """The user must refresh or choose another action."""


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    version: int = Field(ge=0)
    kind: Literal["key", "text", "no_answer", "resolve", "release", "hold"]
    value: str = Field(default="", max_length=600)

    @field_validator("value")
    @classmethod
    def strip_value(cls, v):
        return v.strip()


class Details(BaseModel):
    """Only information supplied in this turn. Missing facts must stay null."""
    model_config = ConfigDict(extra="forbid")
    intent: Literal["details", "unavailable", "cancel", "reschedule", "question", "unclear"]
    problem: str | None = Field(default=None, max_length=180)
    landmark: str | None = Field(default=None, max_length=140)
    slot: Literal["09", "11", "14", "16"] | None = None
    ambiguous_time: bool = False
    urgent: bool = False
    opt_out: bool = False
    language: Literal["en", "hi"] = "en"

    @field_validator("landmark", "problem")
    @classmethod
    def clean(cls, v):
        return (v.strip() or None) if v else None

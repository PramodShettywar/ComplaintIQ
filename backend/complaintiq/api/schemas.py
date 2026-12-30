"""Request models. Responses are plain JSON documented in API_DOCUMENTATION.md."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..config import get_settings


class _Text(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=5, description="Complaint text. PII is masked before storage.")

    @field_validator("text")
    @classmethod
    def _check(cls, v: str) -> str:
        if len(v) > get_settings().max_complaint_chars:
            raise ValueError(f"text is longer than {get_settings().max_complaint_chars} characters")
        if "\x00" in v:
            raise ValueError("text contains invalid characters")
        return v


class AnalyzeIn(_Text):
    customer_id: str | None = Field(default=None, pattern=r"^CUST\d{4,10}$", description="Synthetic customer ID")


class ComplaintIn(AnalyzeIn):
    channel: Literal["Mobile App", "Email", "Call Centre", "Branch", "Web Portal", "Social Media"] = "Web Portal"


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["Open", "In Progress", "Awaiting Customer", "Escalated", "Resolved"]
    reason: str = Field(min_length=5, max_length=500)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "correct"]
    issue: str | None = None
    priority: Literal["Critical", "High", "Medium", "Low"] | None = None
    note: str = Field(default="", max_length=500)


class ClusterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rca_status: Literal["detected_pattern", "confirmed", "rejected"]
    cause: str | None = Field(default=None, max_length=500)


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=3, max_length=500)

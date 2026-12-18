from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.engines.risk import RiskRules
from app.models.corridor import Identifier, PlanningStart


class PlanningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    planning_session: Identifier | None = None
    planning_start: PlanningStart
    mode: Literal["live", "historical", "hypothetical"] = "live"
    scenario: Literal["favorable", "deterioration", "primary_route_disruption", "missing_forecasts",
                      "insufficient_capacity", "unavailable_vehicle", "missed_targets"] | None = None
    window_minutes: int = Field(default=360, ge=0, le=360)
    interval_minutes: int = Field(default=30, ge=30, le=360)
    allow_review: bool = False
    blocked_route_ids: list[Identifier] = Field(default_factory=list, max_length=6)
    unavailable_vehicle_ids: list[Identifier] = Field(default_factory=list, max_length=12)
    rules: RiskRules = Field(default_factory=RiskRules)

    @field_validator("planning_start", mode="before")
    @classmethod
    def iso_start(cls, value):
        if not isinstance(value, datetime) and (not isinstance(value, str) or "T" not in value):
            raise ValueError("Use an ISO 8601 timestamp with a UTC offset")
        return value

    @model_validator(mode="after")
    def validate_mode(self):
        if (self.mode == "hypothetical") != (self.scenario is not None):
            raise ValueError("A scenario is required only in hypothetical mode")
        # Keep ample space for departure and travel arithmetic.
        if not 2000 <= self.planning_start.year <= 2100:
            raise ValueError("Unsupported planning date")
        return self


class ProposalRequest(PlanningRequest):
    planning_session: Identifier = "demo"
    review_lead_minutes: int = Field(default=5, ge=1, le=30)

    @model_validator(mode="after")
    def live_only(self):
        if self.mode != "live":
            raise ValueError("Persisted proposals use live mode")
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    acknowledge_review: bool = False


class LockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    shipment_ids: list[Identifier] = Field(min_length=1, max_length=32)

"""Pydantic data models shared across tools, agents, and API endpoints."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ComfortTier = Literal["budget", "standard", "luxury"]


class TripRequest(BaseModel):
    """Normalized traveler specifications for feasibility evaluation and planning."""

    origin: str = Field(..., min_length=2, description="Origin city or IATA airport code")
    destination: str = Field(..., min_length=2, description="Destination city or region")
    start_date: date = Field(..., description="Departure date (YYYY-MM-DD)")
    end_date: date = Field(..., description="Return date (YYYY-MM-DD)")
    nights: int = Field(default=0, ge=1, description="Number of lodging nights")
    travelers: int = Field(default=2, ge=1, le=20, description="Total number of travelers")
    total_budget_usd: float = Field(..., gt=0, description="Maximum total group budget in USD")
    comfort_tier: ComfortTier = Field(
        default="standard", description="Preferred comfort level: budget, standard, or luxury"
    )
    interests: list[str] = Field(
        default_factory=lambda: ["culture", "food"],
        description="Activity categories of interest",
    )
    notes: str | None = Field(default=None, description="Additional traveler notes or constraints")

    @model_validator(mode="before")
    @classmethod
    def compute_nights_if_missing(cls, values: Any) -> Any:
        if isinstance(values, dict):
            start = values.get("start_date")
            end = values.get("end_date")
            if start and end:
                start_d = date.fromisoformat(start) if isinstance(start, str) else start
                end_d = date.fromisoformat(end) if isinstance(end, str) else end
                delta = (end_d - start_d).days
                if delta <= 0:
                    raise ValueError("end_date must be after start_date")
                values["nights"] = delta
        return values


class CostFloorBreakdown(BaseModel):
    """Minimum realistic costs required to make the trip viable."""

    min_flights_usd: float = Field(..., ge=0)
    min_hotel_usd: float = Field(..., ge=0)
    rooms_required: int = Field(..., ge=1)
    min_meals_transit_usd: float = Field(..., ge=0)
    total_floor_usd: float = Field(..., ge=0)


class FeasibilityAlternative(BaseModel):
    """Pre-verified adjustment that turns an infeasible request into a feasible trip."""

    label: str
    action_type: Literal[
        "increase_budget",
        "change_destination",
        "adjust_dates_or_duration",
        "downgrade_tier",
    ]
    summary: str
    estimated_total_usd: float = Field(..., ge=0)
    patch: dict[str, Any] = Field(default_factory=dict)


class FeasibilityReport(BaseModel):
    """Structured output of Stage 1 Feasibility Gate."""

    feasible: bool
    budget_feasible: bool
    duration_feasible: bool
    status_reason: str
    budget_usd: float
    floor_breakdown: CostFloorBreakdown
    tier_estimated_floor_usd: float
    headroom_usd: float
    shortfall_usd: float
    transit_hours_one_way: float
    recommended_min_nights: int
    season_label: str
    seasonal_advisory: str | None = None
    warnings: list[str] = Field(default_factory=list)
    alternatives: list[FeasibilityAlternative] = Field(default_factory=list)


class FlightOption(BaseModel):
    """Synthetic round-trip flight option."""

    flight_id: str
    airline: str
    cabin: Literal["economy", "premium_economy", "business"]
    stops: int
    duration_hours_one_way: float
    price_per_person_usd: float
    total_group_price_usd: float
    notes: str = ""


class HotelOption(BaseModel):
    """Synthetic hotel/lodging option including occupancy and tax math."""

    hotel_id: str
    name: str
    neighborhood: str
    tier: ComfortTier
    stars: int = Field(..., ge=1, le=5)
    rooms_required: int = Field(..., ge=1)
    nightly_rate_per_room_usd: float
    tax_rate_pct: float
    total_stay_with_tax_usd: float
    amenities: list[str] = Field(default_factory=list)


class ActivityOption(BaseModel):
    """Curated destination activity option."""

    activity_id: str
    title: str
    category: str
    duration_hours: float
    price_per_person_usd: float
    total_group_price_usd: float
    highlights: str


class ScheduledActivity(BaseModel):
    """Activity scheduled into a specific itinerary day."""

    time_slot: Literal["morning", "afternoon", "evening"]
    title: str
    category: str
    duration_hours: float
    group_cost_usd: float
    notes: str = ""


class DayItinerary(BaseModel):
    """Single day plan within a verified trip itinerary."""

    day_number: int = Field(..., ge=1)
    date_str: str
    theme: str
    activities: list[ScheduledActivity] = Field(default_factory=list)
    meals_and_transit_usd: float = Field(..., ge=0)
    day_total_usd: float = Field(..., ge=0)


class CostSummary(BaseModel):
    """Itemized budget ledger for a complete trip plan."""

    flights_usd: float
    hotel_usd: float
    meals_and_transit_usd: float
    activities_usd: float
    total_estimated_usd: float
    budget_usd: float
    remaining_budget_usd: float


class BudgetAuditResult(BaseModel):
    """Deterministic verification result emitted by audit_itinerary_budget."""

    approved: bool
    within_budget: bool
    schedule_valid: bool
    cost_summary: CostSummary
    overrun_usd: float = 0.0
    issues: list[str] = Field(default_factory=list)


class VerifiedTripPlan(BaseModel):
    """Final budget-audited trip itinerary."""

    trip_request: TripRequest
    selected_flight: FlightOption
    selected_hotel: HotelOption
    days: list[DayItinerary]
    cost_summary: CostSummary
    highlights: list[str] = Field(default_factory=list)
    artifact_filename: str | None = None

"""Strict Pydantic data models for all VoyageGate tool inputs, outputs, and agent state."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ComfortTier = Literal["budget", "standard", "luxury"]


class ToolSchemaModel(BaseModel):
    """Base Pydantic schema for tool inputs and outputs with dict-read helpers."""

    def __getitem__(self, item: str) -> Any:
        return self.model_dump(mode="json")[item]

    def __contains__(self, item: object) -> bool:
        return isinstance(item, str) and item in self.model_dump(mode="json")

    def get(self, key: str, default: Any = None) -> Any:
        return self.model_dump(mode="json").get(key, default)


class TripRequest(ToolSchemaModel):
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


class TripPatchSpec(ToolSchemaModel):
    """Typed parameter overrides used by 1-click feasibility remediation actions."""

    origin: str | None = None
    destination: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    travelers: int | None = None
    total_budget_usd: float | None = None
    comfort_tier: ComfortTier | None = None


class CostFloorBreakdown(ToolSchemaModel):
    """Minimum realistic costs required to make the trip viable."""

    min_flights_usd: float = Field(..., ge=0)
    min_hotel_usd: float = Field(..., ge=0)
    rooms_required: int = Field(..., ge=1)
    min_meals_transit_usd: float = Field(..., ge=0)
    total_floor_usd: float = Field(..., ge=0)


class FeasibilityAlternative(ToolSchemaModel):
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
    patch: TripPatchSpec = Field(default_factory=TripPatchSpec)


class SeasonalityResponse(ToolSchemaModel):
    """Structured seasonality and weather report returned by check_destination_seasonality."""

    destination: str
    country: str
    month: int = Field(..., ge=1, le=12)
    season_label: Literal["peak", "shoulder", "off_peak"]
    price_multiplier: float = Field(..., gt=0)
    weather_summary: str
    seasonal_advisory: str | None = None
    off_peak_months: list[int] = Field(default_factory=list)


class AlternativesResponse(ToolSchemaModel):
    """Structured list of pre-verified feasible trip adjustments."""

    alternatives: list[FeasibilityAlternative] = Field(default_factory=list)
    count: int = Field(..., ge=0)


class FeasibilityReport(ToolSchemaModel):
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


class FlightOption(ToolSchemaModel):
    """Synthetic round-trip flight option."""

    flight_id: str
    airline: str
    cabin: Literal["economy", "premium_economy", "business"]
    stops: int
    duration_hours_one_way: float
    price_per_person_usd: float
    total_group_price_usd: float
    notes: str = ""


class FlightSearchResponse(ToolSchemaModel):
    """Typed output of search_flights."""

    route: str
    travelers: int = Field(..., ge=1)
    flights: list[FlightOption] = Field(default_factory=list)


class HotelOption(ToolSchemaModel):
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


class HotelSearchResponse(ToolSchemaModel):
    """Typed output of search_hotels."""

    destination: str
    nights: int = Field(..., ge=1)
    rooms_required: int = Field(..., ge=1)
    hotels: list[HotelOption] = Field(default_factory=list)


class ActivityOption(ToolSchemaModel):
    """Curated destination activity option."""

    activity_id: str
    title: str
    category: str
    duration_hours: float
    price_per_person_usd: float
    total_group_price_usd: float
    highlights: str


class ActivitySearchResponse(ToolSchemaModel):
    """Typed output of search_activities."""

    destination: str
    travelers: int = Field(..., ge=1)
    activities: list[ActivityOption] = Field(default_factory=list)


class DayActivitySelection(ToolSchemaModel):
    """Strict Pydantic input schema for a single day's proposed activities in audit_itinerary_budget."""

    day_number: int = Field(..., ge=1, description="1-indexed day number of the trip")
    theme: str = Field(..., min_length=1, description="Short theme title for this day")
    activity_ids: list[str] = Field(
        default_factory=list,
        description="List of activity_id strings selected from search_activities",
    )
    notes: str = Field(default="", description="Optional pacing or dining note for the day")


class ScheduledActivity(ToolSchemaModel):
    """Activity scheduled into a specific itinerary day."""

    time_slot: Literal["morning", "afternoon", "evening"]
    title: str
    category: str
    duration_hours: float
    group_cost_usd: float
    notes: str = ""


class DayItinerary(ToolSchemaModel):
    """Single day plan within a verified trip itinerary."""

    day_number: int = Field(..., ge=1)
    date_str: str
    theme: str
    activities: list[ScheduledActivity] = Field(default_factory=list)
    meals_and_transit_usd: float = Field(..., ge=0)
    day_total_usd: float = Field(..., ge=0)


class CostSummary(ToolSchemaModel):
    """Itemized budget ledger for a complete trip plan."""

    flights_usd: float
    hotel_usd: float
    meals_and_transit_usd: float
    activities_usd: float
    total_estimated_usd: float
    budget_usd: float
    remaining_budget_usd: float


class BudgetAuditResult(ToolSchemaModel):
    """Deterministic verification result emitted by audit_itinerary_budget."""

    approved: bool
    within_budget: bool
    schedule_valid: bool
    cost_summary: CostSummary
    overrun_usd: float = 0.0
    issues: list[str] = Field(default_factory=list)


class ItineraryApprovalResponse(ToolSchemaModel):
    """Typed output of approve_itinerary."""

    approved: bool
    artifact_filename: str | None = None
    total_estimated_usd: float | None = None
    remaining_budget_usd: float | None = None
    error: str | None = None
    issues: list[str] = Field(default_factory=list)


class TravelerPreferencesData(ToolSchemaModel):
    """Structured user-scoped preferences stored across sessions."""

    home_origin: str | None = None
    preferred_tier: ComfortTier | None = None
    interests: list[str] = Field(default_factory=list)
    past_destinations: list[str] = Field(default_factory=list)


class PreferenceSaveResponse(ToolSchemaModel):
    """Typed output of save_traveler_preferences."""

    saved: bool
    background_consolidation_scheduled: bool = False
    reason: str | None = None
    preferences: TravelerPreferencesData = Field(default_factory=TravelerPreferencesData)


class PreferenceRecallResponse(ToolSchemaModel):
    """Typed output of recall_traveler_preferences."""

    preferences: TravelerPreferencesData = Field(default_factory=TravelerPreferencesData)
    memories: list[str] = Field(default_factory=list)


class ReservationHoldResponse(ToolSchemaModel):
    """Typed output of place_reservation_hold (Human-in-the-Loop gated action)."""

    status: Literal["confirmed", "pending_confirmation", "rejected", "error"]
    hold_reference: str | None = None
    destination: str | None = None
    flight_id: str | None = None
    hotel_id: str | None = None
    total_committed_usd: float | None = None
    message: str


class VerifiedTripPlan(ToolSchemaModel):
    """Final budget-audited trip itinerary."""

    trip_request: TripRequest
    selected_flight: FlightOption
    selected_hotel: HotelOption
    days: list[DayItinerary]
    cost_summary: CostSummary
    highlights: list[str] = Field(default_factory=list)
    artifact_filename: str | None = None

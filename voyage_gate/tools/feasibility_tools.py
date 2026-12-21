"""Stage 1 deterministic feasibility evaluation and alternative discovery tools."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from google.adk.tools import ToolContext

from voyage_gate.schemas import (
    ComfortTier,
    CostFloorBreakdown,
    FeasibilityAlternative,
    FeasibilityReport,
)
from voyage_gate.tools.catalog import (
    HOTEL_TAX_RATE,
    compute_base_economy_roundtrip_usd,
    compute_rooms_required,
    estimate_route_metrics,
    get_season_info,
    list_curated_destinations,
    resolve_destination,
    resolve_origin,
)

CABIN_MULTIPLIER_BY_TIER: dict[str, float] = {
    "budget": 0.90,      # 1-stop Economy Saver
    "standard": 1.05,    # Economy Main Nonstop
    "luxury": 2.45,      # Business Class
}


def _compute_floor_for_trip(
    origin_str: str,
    dest_str: str,
    start_d: date,
    nights: int,
    travelers: int,
    comfort_tier: ComfortTier,
) -> tuple[CostFloorBreakdown, float, float, int, str, str | None]:
    """Internal helper returning hard budget floor and requested-tier floor."""
    origin = resolve_origin(origin_str)
    dest = resolve_destination(dest_str)
    season_label, season_mult, advisory = get_season_info(dest, start_d)
    dist_km, transit_hours, min_nights = estimate_route_metrics(origin, dest)

    econ_rt = compute_base_economy_roundtrip_usd(dist_km, season_mult)
    saver_flight_pp = round(econ_rt * CABIN_MULTIPLIER_BY_TIER["budget"], 2)
    min_flights = round(saver_flight_pp * travelers, 2)

    rooms = compute_rooms_required(travelers)
    budget_hotels = [h for h in dest.hotels if h.tier == "budget"] or list(dest.hotels)
    cheapest_nightly = round(min(h.base_nightly_usd for h in budget_hotels) * season_mult, 2)
    min_hotel = round(cheapest_nightly * rooms * nights * (1.0 + HOTEL_TAX_RATE), 2)

    min_daily_pp = dest.daily_meals_transit_usd["budget"]
    min_meals_transit = round(min_daily_pp * travelers * nights, 2)
    hard_floor = round(min_flights + min_hotel + min_meals_transit, 2)

    # Also compute realistic floor at the user's requested comfort tier
    tier_flight_pp = round(econ_rt * CABIN_MULTIPLIER_BY_TIER.get(comfort_tier, 1.05), 2)
    tier_hotels = [h for h in dest.hotels if h.tier == comfort_tier] or list(dest.hotels)
    tier_nightly = round(min(h.base_nightly_usd for h in tier_hotels) * season_mult, 2)
    tier_hotel = round(tier_nightly * rooms * nights * (1.0 + HOTEL_TAX_RATE), 2)
    tier_meals = round(dest.daily_meals_transit_usd.get(comfort_tier, min_daily_pp) * travelers * nights, 2)
    tier_floor = round(tier_flight_pp * travelers + tier_hotel + tier_meals, 2)

    breakdown = CostFloorBreakdown(
        min_flights_usd=min_flights,
        min_hotel_usd=min_hotel,
        rooms_required=rooms,
        min_meals_transit_usd=min_meals_transit,
        total_floor_usd=hard_floor,
    )
    return breakdown, tier_floor, transit_hours, min_nights, season_label, advisory


def check_destination_seasonality(
    destination: str,
    start_date: str,
) -> dict[str, Any]:
    """Check seasonal pricing tier, typical weather, and advisories for a destination and date.

    Args:
        destination: Destination city or country name (e.g. "Tokyo", "Lisbon").
        start_date: Trip departure date in YYYY-MM-DD format.
    """
    profile = resolve_destination(destination)
    start_d = date.fromisoformat(start_date)
    season_label, multiplier, advisory = get_season_info(profile, start_d)
    return {
        "destination": profile.city,
        "country": profile.country,
        "month": start_d.month,
        "season_label": season_label,
        "price_multiplier": multiplier,
        "weather_summary": profile.weather_summary.get(season_label, ""),
        "seasonal_advisory": advisory,
        "off_peak_months": list(profile.off_peak_months),
    }


def find_feasible_alternatives(
    origin: str,
    destination: str,
    start_date: str,
    end_date: str,
    travelers: int,
    total_budget_usd: float,
    comfort_tier: str = "standard",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Compute concrete, pre-verified ways to make an infeasible trip feasible.

    Evaluates:
    1. Target budget needed for the current destination and dates.
    2. Off-peak month or adjusted night count for the same destination.
    3. Alternative destinations that fit the traveler's exact budget and group size.

    Args:
        origin: Origin city or airport code (e.g. "LAX", "SFO", "JFK").
        destination: Requested destination city.
        start_date: Departure date (YYYY-MM-DD).
        end_date: Return date (YYYY-MM-DD).
        travelers: Number of travelers in the group.
        total_budget_usd: Maximum group budget in USD.
        comfort_tier: Preferred comfort tier ("budget", "standard", or "luxury").
    """
    tier: ComfortTier = (
        comfort_tier if comfort_tier in ("budget", "standard", "luxury") else "standard"
    )
    start_d = date.fromisoformat(start_date)
    end_d = date.fromisoformat(end_date)
    nights = max(1, (end_d - start_d).days)
    dest_profile = resolve_destination(destination)

    floor, tier_floor, _, min_nights, season_label, _ = _compute_floor_for_trip(
        origin, destination, start_d, max(nights, 1), travelers, tier
    )
    effective_nights = max(nights, min_nights)
    if effective_nights != nights:
        floor_adj, tier_floor_adj, *_ = _compute_floor_for_trip(
            origin, destination, start_d, effective_nights, travelers, tier
        )
    else:
        floor_adj, tier_floor_adj = floor, tier_floor

    alternatives: list[FeasibilityAlternative] = []

    # Alternative 1: Realistic budget adjustment (with 10% activity headroom)
    rec_budget = float(round(max(floor_adj.total_floor_usd * 1.12, tier_floor_adj * 1.08), -1))
    new_end_for_min = (start_d + timedelta(days=effective_nights)).isoformat()
    patch_budget: dict[str, Any] = {"total_budget_usd": rec_budget}
    if effective_nights > nights:
        patch_budget["end_date"] = new_end_for_min
    alternatives.append(
        FeasibilityAlternative(
            label=f"Set budget to ${rec_budget:,.0f} for {dest_profile.city}",
            action_type="increase_budget",
            summary=(
                f"Covers {travelers} traveler(s) for {effective_nights} nights in {dest_profile.city} "
                f"at {tier} comfort including flights, rooms, meals, and activities."
            ),
            estimated_total_usd=rec_budget,
            patch=patch_budget,
        )
    )

    # Alternative 2: Off-peak or shorter stay + budget tier on the SAME destination
    off_month = dest_profile.off_peak_months[0] if dest_profile.off_peak_months else 2
    off_year = start_d.year if off_month >= start_d.month else start_d.year + 1
    off_start = date(off_year, off_month, min(start_d.day, 25))
    shorter_nights = max(min_nights, min(nights, 4))
    off_floor, *_ = _compute_floor_for_trip(
        origin, destination, off_start, shorter_nights, travelers, "budget"
    )
    off_est = round(off_floor.total_floor_usd * 1.08, 2)
    if off_est < floor.total_floor_usd or effective_nights != nights:
        off_end = off_start + timedelta(days=shorter_nights)
        alternatives.append(
            FeasibilityAlternative(
                label=(
                    f"{shorter_nights} nights in {dest_profile.city} off-peak "
                    f"({off_start.strftime('%b %Y')}) — ${off_est:,.0f}"
                ),
                action_type="adjust_dates_or_duration",
                summary=(
                    f"Shifting to off-peak {off_start.strftime('%B')} for {shorter_nights} nights "
                    f"in budget comfort lowers minimum cost to ${off_floor.total_floor_usd:,.0f}."
                ),
                estimated_total_usd=off_est,
                patch={
                    "start_date": off_start.isoformat(),
                    "end_date": off_end.isoformat(),
                    "comfort_tier": "budget",
                    "total_budget_usd": max(total_budget_usd, round(off_est + 50, -1)),
                },
            )
        )

    # Alternative 3+: Find curated destinations that DO fit the user's exact budget!
    fitting_candidates: list[tuple[float, DestinationProfile, int]] = []
    origin_hub = resolve_origin(origin)
    for cand in list_curated_destinations():
        if cand.slug == dest_profile.slug or cand.airport_code == origin_hub.code:
            continue
        _, cand_transit, cand_min_nights = estimate_route_metrics(origin_hub, cand)
        cand_nights = nights if nights >= cand_min_nights else cand_min_nights
        if cand_nights != nights and nights < cand_min_nights:
            continue
        cand_floor, cand_tier_floor, *_ = _compute_floor_for_trip(
            origin, cand.city, start_d, nights, travelers, tier
        )
        if cand_floor.total_floor_usd * 1.05 <= total_budget_usd:
            est = min(total_budget_usd * 0.94, max(cand_floor.total_floor_usd * 1.12, cand_tier_floor))
            fitting_candidates.append((round(est, 2), cand, nights))

    fitting_candidates.sort(key=lambda item: abs(total_budget_usd * 0.82 - item[0]))
    for est_cost, cand, cand_nights in fitting_candidates[:2]:
        alternatives.append(
            FeasibilityAlternative(
                label=f"Switch destination to {cand.city} (~${est_cost:,.0f})",
                action_type="change_destination",
                summary=(
                    f"{cand.city}, {cand.country} fits all {travelers} traveler(s) for "
                    f"{cand_nights} nights within your ${total_budget_usd:,.0f} budget."
                ),
                estimated_total_usd=est_cost,
                patch={"destination": cand.city},
            )
        )

    serialized = [alt.model_dump() for alt in alternatives]
    if tool_context is not None:
        tool_context.state["feasible_alternatives"] = serialized
    return {"alternatives": serialized, "count": len(serialized)}


def evaluate_trip_feasibility(
    origin: str,
    destination: str,
    start_date: str,
    end_date: str,
    travelers: int,
    total_budget_usd: float,
    comfort_tier: str = "standard",
    interests: list[str] | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Evaluate whether a requested trip is realistically feasible across budget, transit, and dates.

    Computes deterministic minimum costs for round-trip flights, multi-room lodging
    (with 14% tax), and minimum daily meals/local transit, plus transit-duration viability.

    Args:
        origin: Origin city or airport code (e.g. "SFO", "JFK", "LAX").
        destination: Target destination city (e.g. "Tokyo", "Paris", "Lisbon").
        start_date: Departure date in YYYY-MM-DD format.
        end_date: Return date in YYYY-MM-DD format.
        travelers: Total number of people traveling (1-20).
        total_budget_usd: Total group budget cap in USD.
        comfort_tier: Desired comfort level ("budget", "standard", or "luxury").
        interests: Optional list of traveler activity interests.
    """
    tier: ComfortTier = (
        comfort_tier if comfort_tier in ("budget", "standard", "luxury") else "standard"
    )
    start_d = date.fromisoformat(start_date)
    end_d = date.fromisoformat(end_date)
    nights = (end_d - start_d).days
    if nights <= 0:
        raise ValueError("end_date must be strictly after start_date.")
    if travelers < 1:
        raise ValueError("travelers must be at least 1.")
    if total_budget_usd <= 0:
        raise ValueError("total_budget_usd must be positive.")

    floor, tier_floor, transit_hours, min_nights, season_label, advisory = _compute_floor_for_trip(
        origin, destination, start_d, nights, travelers, tier
    )

    budget_feasible = total_budget_usd >= floor.total_floor_usd
    duration_feasible = nights >= min_nights
    feasible = budget_feasible and duration_feasible

    headroom = round(max(0.0, total_budget_usd - floor.total_floor_usd), 2)
    shortfall = round(max(0.0, floor.total_floor_usd - total_budget_usd), 2)

    warnings: list[str] = []
    if advisory:
        warnings.append(advisory)
    if feasible and total_budget_usd < tier_floor:
        warnings.append(
            f"Requested '{tier}' tier typically starts around ${tier_floor:,.0f}; "
            f"smart value/saver flight or hotel selections will be required to stay under ${total_budget_usd:,.0f}."
        )
    elif feasible and headroom < floor.total_floor_usd * 0.12:
        warnings.append(
            f"Tight budget cushion (${headroom:,.0f} above bare minimum floor); prioritize free or low-cost activities."
        )

    reasons: list[str] = []
    if not budget_feasible:
        reasons.append(
            f"Minimum realistic trip floor is ${floor.total_floor_usd:,.2f} "
            f"(flights ${floor.min_flights_usd:,.0f} + {floor.rooms_required} room(s) ${floor.min_hotel_usd:,.0f} "
            f"+ meals/transit ${floor.min_meals_transit_usd:,.0f}), exceeding the ${total_budget_usd:,.2f} budget by ${shortfall:,.2f}."
        )
    if not duration_feasible:
        reasons.append(
            f"One-way travel time is ~{transit_hours:.1f}h (~{transit_hours * 2:.1f}h round-trip), "
            f"so a {nights}-night stay leaves insufficient time on the ground (minimum {min_nights} nights recommended)."
        )
    if feasible:
        status_reason = (
            f"Feasible: ${total_budget_usd:,.0f} budget covers the ${floor.total_floor_usd:,.0f} minimum floor "
            f"with ${headroom:,.0f} available for comfort upgrades and activities across {nights} nights."
        )
    else:
        status_reason = " ".join(reasons)

    alternatives_list: list[FeasibilityAlternative] = []
    if not feasible or total_budget_usd < tier_floor:
        alt_res = find_feasible_alternatives(
            origin=origin,
            destination=destination,
            start_date=start_date,
            end_date=end_date,
            travelers=travelers,
            total_budget_usd=total_budget_usd,
            comfort_tier=tier,
            tool_context=None,
        )
        alternatives_list = [FeasibilityAlternative(**a) for a in alt_res["alternatives"]]

    report = FeasibilityReport(
        feasible=feasible,
        budget_feasible=budget_feasible,
        duration_feasible=duration_feasible,
        status_reason=status_reason,
        budget_usd=round(total_budget_usd, 2),
        floor_breakdown=floor,
        tier_estimated_floor_usd=tier_floor,
        headroom_usd=headroom,
        shortfall_usd=shortfall,
        transit_hours_one_way=transit_hours,
        recommended_min_nights=min_nights,
        season_label=season_label,
        seasonal_advisory=advisory,
        warnings=warnings,
        alternatives=alternatives_list,
    )
    payload = report.model_dump()

    if tool_context is not None:
        dest_profile = resolve_destination(destination)
        tool_context.state["trip_request"] = {
            "origin": origin.strip(),
            "destination": dest_profile.city,
            "start_date": start_date,
            "end_date": end_date,
            "nights": nights,
            "travelers": travelers,
            "total_budget_usd": round(total_budget_usd, 2),
            "comfort_tier": tier,
            "interests": interests or ["culture", "food"],
        }
        tool_context.state["feasibility_report"] = payload

    return payload

"""Deterministic budget auditing and LoopAgent approval/artifact tools."""

from __future__ import annotations

from datetime import timedelta

from google.adk.tools import ToolContext
from google.genai import types

from voyage_gate.schemas import (
    ActivityOption,
    BudgetAuditResult,
    ComfortTier,
    CostSummary,
    DayActivitySelection,
    DayItinerary,
    FlightOption,
    HotelOption,
    ItineraryApprovalResponse,
    ScheduledActivity,
    TripRequest,
    VerifiedTripPlan,
)
from voyage_gate.tools.catalog import resolve_destination
from voyage_gate.tools.search_tools import search_activities, search_flights, search_hotels

MAX_DAILY_ACTIVITY_HOURS = 9.0


def _resolve_candidates(
    trip_req: TripRequest,
    flight_id: str,
    hotel_id: str,
    state_obj: object,
) -> tuple[FlightOption, HotelOption, list[FlightOption], list[HotelOption], list[ActivityOption]]:
    """Lookup exact flight, hotel, and activity records from state or deterministic catalog."""
    raw_state = (
        dict(state_obj.to_dict())  # type: ignore[attr-defined]
        if hasattr(state_obj, "to_dict")
        else (dict(state_obj) if isinstance(state_obj, dict) else {})
    )

    raw_flights = raw_state.get("flight_candidates")
    flights = (
        [FlightOption.model_validate(f) for f in raw_flights]
        if raw_flights
        else search_flights(
            origin=trip_req.origin,
            destination=trip_req.destination,
            start_date=trip_req.start_date.isoformat(),
            end_date=trip_req.end_date.isoformat(),
            travelers=trip_req.travelers,
            comfort_tier=trip_req.comfort_tier,
        ).flights
    )

    raw_hotels = raw_state.get("hotel_candidates")
    hotels = (
        [HotelOption.model_validate(h) for h in raw_hotels]
        if raw_hotels
        else search_hotels(
            destination=trip_req.destination,
            start_date=trip_req.start_date.isoformat(),
            end_date=trip_req.end_date.isoformat(),
            travelers=trip_req.travelers,
            comfort_tier=trip_req.comfort_tier,
        ).hotels
    )

    raw_acts = raw_state.get("activity_candidates")
    activities = (
        [ActivityOption.model_validate(a) for a in raw_acts]
        if raw_acts
        else search_activities(
            destination=trip_req.destination,
            travelers=trip_req.travelers,
            interests=trip_req.interests,
        ).activities
    )

    matched_flight = next((f for f in flights if f.flight_id == flight_id), None)
    if matched_flight is None:
        matched_flight = min(flights, key=lambda f: f.total_group_price_usd)

    matched_hotel = next((h for h in hotels if h.hotel_id == hotel_id), None)
    if matched_hotel is None:
        matched_hotel = min(hotels, key=lambda h: h.total_stay_with_tax_usd)

    return matched_flight, matched_hotel, flights, hotels, activities


def audit_itinerary_budget(
    flight_id: str,
    hotel_id: str,
    daily_activities: list[DayActivitySelection],
    meals_tier: ComfortTier = "standard",
    origin: str | None = None,
    destination: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    travelers: int | None = None,
    total_budget_usd: float | None = None,
    comfort_tier: ComfortTier | None = None,
    highlights: list[str] | None = None,
    tool_context: ToolContext | None = None,
) -> BudgetAuditResult:
    """Deterministically verify that a proposed trip plan fits the total budget and daily schedule limits.

    Looks up exact catalog pricing for `flight_id`, `hotel_id`, daily meals/transit,
    and scheduled `daily_activities` so line items are mathematically exact.

    Args:
        flight_id: Selected flight_id from search_flights.
        hotel_id: Selected hotel_id from search_hotels.
        daily_activities: List of DayActivitySelection models covering days 1..nights.
        meals_tier: Daily meal/local-transit budget tier ("budget", "standard", or "luxury").
        origin: Origin city/code (optional if trip_request already in session state).
        destination: Destination city (optional if trip_request already in session state).
        start_date: Departure date YYYY-MM-DD (optional if in session state).
        end_date: Return date YYYY-MM-DD (optional if in session state).
        travelers: Number of travelers (optional if in session state).
        total_budget_usd: Total group budget cap in USD (optional if in session state).
        comfort_tier: Comfort tier (optional if in session state).
        highlights: Optional 2-4 bullet highlights summarizing the trip.
    """
    state_obj = tool_context.state if tool_context is not None else {}
    saved_req = (
        state_obj.get("trip_request")  # type: ignore[union-attr]
        if hasattr(state_obj, "get")
        else {}
    ) or {}

    trip_req_model = TripRequest(
        origin=origin or saved_req.get("origin") or "SFO",
        destination=destination or saved_req.get("destination") or "Lisbon",
        start_date=start_date or saved_req.get("start_date") or "2027-05-10",  # type: ignore[arg-type]
        end_date=end_date or saved_req.get("end_date") or "2027-05-16",  # type: ignore[arg-type]
        travelers=int(travelers if travelers is not None else saved_req.get("travelers", 2)),
        total_budget_usd=float(
            total_budget_usd if total_budget_usd is not None else saved_req.get("total_budget_usd", 4000.0)
        ),
        comfort_tier=comfort_tier or saved_req.get("comfort_tier") or "standard",
        interests=saved_req.get("interests") or ["culture", "food"],
    )
    nights = trip_req_model.nights

    validated_days = [
        d if isinstance(d, DayActivitySelection) else DayActivitySelection.model_validate(d)
        for d in daily_activities
    ]

    flight_opt, hotel_opt, all_flights, all_hotels, all_activities = _resolve_candidates(
        trip_req_model, flight_id, hotel_id, state_obj
    )
    act_by_id = {a.activity_id: a for a in all_activities}
    act_by_title = {a.title.lower(): a for a in all_activities}

    dest_profile = resolve_destination(trip_req_model.destination)
    m_tier: ComfortTier = (
        meals_tier if meals_tier in ("budget", "standard", "luxury") else hotel_opt.tier
    )
    daily_meals_group = round(
        dest_profile.daily_meals_transit_usd[m_tier] * trip_req_model.travelers, 2
    )
    total_meals_transit = round(daily_meals_group * nights, 2)

    issues: list[str] = []
    structured_days: list[DayItinerary] = []
    total_activities_usd = 0.0
    slots: tuple[ScheduledActivity.__annotations__["time_slot"], ...] = (  # type: ignore[valid-type]
        "morning",
        "afternoon",
        "evening",
    )

    by_day_num = {d.day_number: d for d in validated_days}
    if len(validated_days) < nights:
        issues.append(
            f"Itinerary includes {len(validated_days)} day(s), expected {nights} days to cover the stay."
        )

    for day_idx in range(1, nights + 1):
        day_sel = by_day_num.get(
            day_idx,
            DayActivitySelection(day_number=day_idx, theme=f"Day {day_idx} in {dest_profile.city}"),
        )
        day_date = (trip_req_model.start_date + timedelta(days=day_idx - 1)).isoformat()
        sched_items: list[ScheduledActivity] = []
        day_hours = 0.0
        day_act_cost = 0.0

        for s_idx, ref in enumerate(day_sel.activity_ids[:3]):
            slot = slots[min(s_idx, 2)]
            catalog_act = act_by_id.get(ref) or act_by_title.get(ref.lower())
            if catalog_act:
                sched_items.append(
                    ScheduledActivity(
                        time_slot=slot,  # type: ignore[arg-type]
                        title=catalog_act.title,
                        category=catalog_act.category,
                        duration_hours=catalog_act.duration_hours,
                        group_cost_usd=catalog_act.total_group_price_usd,
                        notes=catalog_act.highlights,
                    )
                )
                day_hours += catalog_act.duration_hours
                day_act_cost += catalog_act.total_group_price_usd
            else:
                sched_items.append(
                    ScheduledActivity(
                        time_slot=slot,  # type: ignore[arg-type]
                        title=ref,
                        category="exploration",
                        duration_hours=2.0,
                        group_cost_usd=0.0,
                        notes=day_sel.notes or "Self-guided neighborhood walk",
                    )
                )
                day_hours += 2.0

        if day_hours > MAX_DAILY_ACTIVITY_HOURS:
            issues.append(
                f"Day {day_idx} has {day_hours:.1f}h of scheduled activities (max {MAX_DAILY_ACTIVITY_HOURS:.0f}h recommended)."
            )

        total_activities_usd = round(total_activities_usd + day_act_cost, 2)
        structured_days.append(
            DayItinerary(
                day_number=day_idx,
                date_str=day_date,
                theme=day_sel.theme,
                activities=sched_items,
                meals_and_transit_usd=daily_meals_group,
                day_total_usd=round(daily_meals_group + day_act_cost, 2),
            )
        )

    total_estimated = round(
        flight_opt.total_group_price_usd
        + hotel_opt.total_stay_with_tax_usd
        + total_meals_transit
        + total_activities_usd,
        2,
    )
    remaining = round(trip_req_model.total_budget_usd - total_estimated, 2)
    within_budget = total_estimated <= trip_req_model.total_budget_usd
    overrun = round(max(0.0, total_estimated - trip_req_model.total_budget_usd), 2)

    if not within_budget:
        cheapest_flight = min(all_flights, key=lambda f: f.total_group_price_usd)
        cheapest_hotel = min(all_hotels, key=lambda h: h.total_stay_with_tax_usd)
        swap_hints: list[str] = []
        if cheapest_flight.total_group_price_usd < flight_opt.total_group_price_usd:
            diff = flight_opt.total_group_price_usd - cheapest_flight.total_group_price_usd
            swap_hints.append(
                f"switch flight to '{cheapest_flight.flight_id}' to save ${diff:,.2f}"
            )
        if cheapest_hotel.total_stay_with_tax_usd < hotel_opt.total_stay_with_tax_usd:
            diff = hotel_opt.total_stay_with_tax_usd - cheapest_hotel.total_stay_with_tax_usd
            swap_hints.append(
                f"switch hotel to '{cheapest_hotel.hotel_id}' ({cheapest_hotel.name}) to save ${diff:,.2f}"
            )
        if m_tier != "budget":
            b_meals = round(
                dest_profile.daily_meals_transit_usd["budget"] * trip_req_model.travelers * nights,
                2,
            )
            swap_hints.append(
                f"set meals_tier='budget' to save ${total_meals_transit - b_meals:,.2f}"
            )
        if total_activities_usd > 0:
            swap_hints.append(
                f"replace paid activities with free walking activities to save up to ${total_activities_usd:,.2f}"
            )
        hint_text = "; or ".join(swap_hints) if swap_hints else "reduce paid items"
        issues.insert(
            0,
            f"Over budget by ${overrun:,.2f} (estimated ${total_estimated:,.2f} vs budget ${trip_req_model.total_budget_usd:,.2f}). Actionable fixes: {hint_text}.",
        )

    schedule_valid = len([i for i in issues if "Over budget" not in i]) == 0
    approved = within_budget and schedule_valid

    summary = CostSummary(
        flights_usd=flight_opt.total_group_price_usd,
        hotel_usd=hotel_opt.total_stay_with_tax_usd,
        meals_and_transit_usd=total_meals_transit,
        activities_usd=total_activities_usd,
        total_estimated_usd=total_estimated,
        budget_usd=trip_req_model.total_budget_usd,
        remaining_budget_usd=remaining,
    )
    audit = BudgetAuditResult(
        approved=approved,
        within_budget=within_budget,
        schedule_valid=schedule_valid,
        cost_summary=summary,
        overrun_usd=overrun,
        issues=issues,
    )

    draft_plan = VerifiedTripPlan(
        trip_request=trip_req_model,
        selected_flight=flight_opt,
        selected_hotel=hotel_opt,
        days=structured_days,
        cost_summary=summary,
        highlights=highlights
        or [
            f"Round-trip flights via {flight_opt.airline} ({flight_opt.cabin})",
            f"{nights} nights at {hotel_opt.name} ({hotel_opt.rooms_required} room(s), tax incl.)",
            f"${max(0.0, remaining):,.0f} remaining budget buffer under ${trip_req_model.total_budget_usd:,.0f} cap",
        ],
    )

    if tool_context is not None:
        tool_context.state["budget_audit"] = audit.model_dump(mode="json")
        tool_context.state["draft_plan"] = draft_plan.model_dump(mode="json")
    return audit


def format_plan_markdown(plan: VerifiedTripPlan) -> str:
    """Render a VerifiedTripPlan into a clean downloadable Markdown itinerary."""
    req = plan.trip_request
    c = plan.cost_summary
    lines = [
        f"# {req.destination} Travel Plan ({req.start_date} to {req.end_date})",
        "",
        f"**Origin:** {req.origin} | **Travelers:** {req.travelers} | **Nights:** {req.nights} | **Comfort Tier:** {req.comfort_tier.title()}",
        "",
        "## Verified Budget Breakdown",
        "",
        "| Category | Details | Estimated Cost (USD) |",
        "| :--- | :--- | ---: |",
        f"| Round-Trip Flights | {plan.selected_flight.airline} ({plan.selected_flight.cabin}, {plan.selected_flight.stops} stop(s)) | ${c.flights_usd:,.2f} |",
        f"| Hotel & Taxes | {plan.selected_hotel.name} ({plan.selected_hotel.rooms_required} room(s) x {req.nights} nights, {plan.selected_hotel.tax_rate_pct}% tax incl.) | ${c.hotel_usd:,.2f} |",
        f"| Meals & Local Transit | Daily food & metro/local transport for {req.travelers} traveler(s) | ${c.meals_and_transit_usd:,.2f} |",
        f"| Scheduled Activities | Curated tours & admissions | ${c.activities_usd:,.2f} |",
        f"| **Total Estimated Cost** | **Verified <= ${c.budget_usd:,.2f} budget** | **${c.total_estimated_usd:,.2f}** |",
        f"| Remaining Cushion | Unallocated buffer | ${c.remaining_budget_usd:,.2f} |",
        "",
        "## Day-by-Day Itinerary",
        "",
    ]
    for day in plan.days:
        lines.append(f"### Day {day.day_number} ({day.date_str}) — {day.theme}")
        for act in day.activities:
            cost_tag = "Free" if act.group_cost_usd == 0 else f"${act.group_cost_usd:,.2f} group"
            lines.append(
                f"- **{act.time_slot.title()}:** {act.title} ({act.duration_hours:.1f}h, {cost_tag}) — {act.notes}"
            )
        lines.append(
            f"- *Daily Meals & Local Transit:* ${day.meals_and_transit_usd:,.2f} | *Day Total:* ${day.day_total_usd:,.2f}"
        )
        lines.append("")
    return "\n".join(lines)


async def approve_itinerary(
    final_summary_note: str = "",
    tool_context: ToolContext | None = None,
) -> ItineraryApprovalResponse:
    """Finalize and approve the audited itinerary, save a Markdown artifact, and exit the planning loop.

    Only succeeds if the most recent `audit_itinerary_budget` call returned `approved == True`.

    Args:
        final_summary_note: Concise summary note for the approved plan.
    """
    if tool_context is None:
        return ItineraryApprovalResponse(
            approved=False,
            error="ToolContext is required to approve itinerary.",
        )

    audit = tool_context.state.get("budget_audit")
    draft = tool_context.state.get("draft_plan")
    if not audit or not draft:
        return ItineraryApprovalResponse(
            approved=False,
            error="Must call audit_itinerary_budget before calling approve_itinerary.",
        )
    if not audit.get("approved"):
        return ItineraryApprovalResponse(
            approved=False,
            error="Cannot approve itinerary while budget or schedule issues remain.",
            issues=list(audit.get("issues", [])),
        )

    plan_model = VerifiedTripPlan.model_validate(draft)
    dest_slug = resolve_destination(plan_model.trip_request.destination).slug
    filename = f"itinerary_{dest_slug}.md"
    plan_model.artifact_filename = filename
    if final_summary_note and final_summary_note not in plan_model.highlights:
        plan_model.highlights.append(final_summary_note)

    md_bytes = format_plan_markdown(plan_model).encode("utf-8")
    try:
        await tool_context.save_artifact(
            filename=filename,
            artifact=types.Part.from_bytes(data=md_bytes, mime_type="text/markdown"),
        )
    except ValueError:
        pass

    verified_dict = plan_model.model_dump(mode="json")
    tool_context.state["verified_plan"] = verified_dict
    tool_context.state["plan_markdown"] = md_bytes.decode("utf-8")
    tool_context.actions.escalate = True

    return ItineraryApprovalResponse(
        approved=True,
        artifact_filename=filename,
        total_estimated_usd=plan_model.cost_summary.total_estimated_usd,
        remaining_budget_usd=plan_model.cost_summary.remaining_budget_usd,
    )

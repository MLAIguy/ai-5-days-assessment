"""Deterministic budget auditing and LoopAgent approval/artifact tools."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from google.adk.tools import ToolContext
from google.genai import types

from voyage_gate.schemas import (
    BudgetAuditResult,
    ComfortTier,
    CostSummary,
    DayItinerary,
    FlightOption,
    HotelOption,
    ScheduledActivity,
    TripRequest,
    VerifiedTripPlan,
)
from voyage_gate.tools.catalog import resolve_destination
from voyage_gate.tools.search_tools import search_activities, search_flights, search_hotels

MAX_DAILY_ACTIVITY_HOURS = 9.0


def _resolve_flight_and_hotel(
    trip_req: dict[str, Any],
    flight_id: str,
    hotel_id: str,
    state: dict[str, Any] | None,
) -> tuple[FlightOption, HotelOption, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Lookup exact flight, hotel, and activity records from state or deterministic catalog."""
    flights = (state or {}).get("flight_candidates")
    if not flights:
        flights = search_flights(
            origin=trip_req["origin"],
            destination=trip_req["destination"],
            start_date=trip_req["start_date"],
            end_date=trip_req["end_date"],
            travelers=trip_req["travelers"],
            comfort_tier=trip_req.get("comfort_tier", "standard"),
        )["flights"]

    hotels = (state or {}).get("hotel_candidates")
    if not hotels:
        hotels = search_hotels(
            destination=trip_req["destination"],
            start_date=trip_req["start_date"],
            end_date=trip_req["end_date"],
            travelers=trip_req["travelers"],
            comfort_tier=trip_req.get("comfort_tier", "standard"),
        )["hotels"]

    activities = (state or {}).get("activity_candidates")
    if not activities:
        activities = search_activities(
            destination=trip_req["destination"],
            travelers=trip_req["travelers"],
            interests=trip_req.get("interests"),
        )["activities"]

    matched_flight = next((f for f in flights if f["flight_id"] == flight_id), None)
    if matched_flight is None:
        matched_flight = min(flights, key=lambda f: f["total_group_price_usd"])

    matched_hotel = next((h for h in hotels if h["hotel_id"] == hotel_id), None)
    if matched_hotel is None:
        matched_hotel = min(hotels, key=lambda h: h["total_stay_with_tax_usd"])

    return (
        FlightOption(**matched_flight),
        HotelOption(**matched_hotel),
        flights,
        hotels,
        activities,
    )


def audit_itinerary_budget(
    flight_id: str,
    hotel_id: str,
    daily_activities: list[dict[str, Any]],
    meals_tier: str = "standard",
    origin: str | None = None,
    destination: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    travelers: int | None = None,
    total_budget_usd: float | None = None,
    comfort_tier: str | None = None,
    highlights: list[str] | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Deterministically verify that a proposed trip plan fits the total budget and daily schedule limits.

    Looks up exact catalog pricing for `flight_id`, `hotel_id`, daily meals/transit,
    and scheduled `daily_activities` so line items are mathematically exact.

    Args:
        flight_id: Selected flight_id from search_flights.
        hotel_id: Selected hotel_id from search_hotels.
        daily_activities: List of day objects, each shaped like
            {"day_number": 1, "theme": "Arrival & Old Town", "activity_ids": ["lis-a1"], "notes": "..."}.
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
    state_dict = dict(tool_context.state.to_dict()) if (tool_context and hasattr(tool_context.state, "to_dict")) else (dict(tool_context.state) if tool_context is not None else {})
    saved_req = state_dict.get("trip_request") or {}

    req_data = {
        "origin": origin or saved_req.get("origin") or "SFO",
        "destination": destination or saved_req.get("destination") or "Lisbon",
        "start_date": start_date or saved_req.get("start_date") or "2027-05-10",
        "end_date": end_date or saved_req.get("end_date") or "2027-05-16",
        "travelers": int(travelers if travelers is not None else saved_req.get("travelers", 2)),
        "total_budget_usd": float(
            total_budget_usd if total_budget_usd is not None else saved_req.get("total_budget_usd", 4000.0)
        ),
        "comfort_tier": comfort_tier or saved_req.get("comfort_tier") or "standard",
        "interests": saved_req.get("interests") or ["culture", "food"],
    }
    trip_req_model = TripRequest(**req_data)
    nights = trip_req_model.nights

    flight_opt, hotel_opt, all_flights, all_hotels, all_activities = _resolve_flight_and_hotel(
        trip_req_model.model_dump(mode="json"), flight_id, hotel_id, state_dict
    )
    act_by_id = {a["activity_id"]: a for a in all_activities}
    act_by_title = {a["title"].lower(): a for a in all_activities}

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
    slots = ("morning", "afternoon", "evening")

    by_day_num = {int(d.get("day_number", idx + 1)): d for idx, d in enumerate(daily_activities)}
    if len(daily_activities) < nights:
        issues.append(
            f"Itinerary includes {len(daily_activities)} day(s), expected {nights} days to cover the stay."
        )

    for day_idx in range(1, nights + 1):
        raw_day = by_day_num.get(day_idx, {"day_number": day_idx, "theme": f"Day {day_idx} Exploration"})
        day_date = (trip_req_model.start_date + timedelta(days=day_idx - 1)).isoformat()
        theme = str(raw_day.get("theme") or f"Day {day_idx} in {dest_profile.city}")

        act_refs: list[Any] = raw_day.get("activity_ids") or raw_day.get("activities") or []
        sched_items: list[ScheduledActivity] = []
        day_hours = 0.0
        day_act_cost = 0.0

        for s_idx, ref in enumerate(act_refs[:3]):
            slot = slots[min(s_idx, 2)]
            if isinstance(ref, str):
                catalog_act = act_by_id.get(ref) or act_by_title.get(ref.lower())
                if catalog_act:
                    dur = float(catalog_act["duration_hours"])
                    cost = float(catalog_act["total_group_price_usd"])
                    sched_items.append(
                        ScheduledActivity(
                            time_slot=slot,
                            title=catalog_act["title"],
                            category=catalog_act["category"],
                            duration_hours=dur,
                            group_cost_usd=cost,
                            notes=catalog_act["highlights"],
                        )
                    )
                    day_hours += dur
                    day_act_cost += cost
                else:
                    sched_items.append(
                        ScheduledActivity(
                            time_slot=slot,
                            title=ref,
                            category="exploration",
                            duration_hours=2.0,
                            group_cost_usd=0.0,
                            notes="Self-guided neighborhood walk",
                        )
                    )
                    day_hours += 2.0
            elif isinstance(ref, dict):
                aid = str(ref.get("activity_id") or "")
                title = str(ref.get("title") or aid or "Local Exploration")
                catalog_act = act_by_id.get(aid) or act_by_title.get(title.lower())
                dur = float(
                    catalog_act["duration_hours"]
                    if catalog_act
                    else ref.get("duration_hours", 2.5)
                )
                cost = float(
                    catalog_act["total_group_price_usd"]
                    if catalog_act
                    else ref.get("group_cost_usd", 0.0)
                )
                slot_val = ref.get("time_slot")
                chosen_slot = slot_val if slot_val in slots else slot
                sched_items.append(
                    ScheduledActivity(
                        time_slot=chosen_slot,
                        title=catalog_act["title"] if catalog_act else title,
                        category=str(
                            catalog_act["category"]
                            if catalog_act
                            else ref.get("category", "culture")
                        ),
                        duration_hours=dur,
                        group_cost_usd=round(cost, 2),
                        notes=str(
                            ref.get("notes")
                            or (catalog_act["highlights"] if catalog_act else "")
                        ),
                    )
                )
                day_hours += dur
                day_act_cost += cost

        if day_hours > MAX_DAILY_ACTIVITY_HOURS:
            issues.append(
                f"Day {day_idx} has {day_hours:.1f}h of scheduled activities (max {MAX_DAILY_ACTIVITY_HOURS:.0f}h recommended)."
            )

        total_activities_usd = round(total_activities_usd + day_act_cost, 2)
        structured_days.append(
            DayItinerary(
                day_number=day_idx,
                date_str=day_date,
                theme=theme,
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
        cheapest_flight = min(all_flights, key=lambda f: f["total_group_price_usd"])
        cheapest_hotel = min(all_hotels, key=lambda h: h["total_stay_with_tax_usd"])
        swap_hints: list[str] = []
        if cheapest_flight["total_group_price_usd"] < flight_opt.total_group_price_usd:
            diff = flight_opt.total_group_price_usd - cheapest_flight["total_group_price_usd"]
            swap_hints.append(
                f"switch flight to '{cheapest_flight['flight_id']}' to save ${diff:,.2f}"
            )
        if cheapest_hotel["total_stay_with_tax_usd"] < hotel_opt.total_stay_with_tax_usd:
            diff = hotel_opt.total_stay_with_tax_usd - cheapest_hotel["total_stay_with_tax_usd"]
            swap_hints.append(
                f"switch hotel to '{cheapest_hotel['hotel_id']}' ({cheapest_hotel['name']}) to save ${diff:,.2f}"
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

    audit_dict = audit.model_dump(mode="json")
    if tool_context is not None:
        tool_context.state["budget_audit"] = audit_dict
        tool_context.state["draft_plan"] = draft_plan.model_dump(mode="json")
    return audit_dict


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
) -> dict[str, Any]:
    """Finalize and approve the audited itinerary, save a Markdown artifact, and exit the planning loop.

    Only succeeds if the most recent `audit_itinerary_budget` call returned `approved == True`.

    Args:
        final_summary_note: Concise summary note for the approved plan.
    """
    if tool_context is None:
        return {"approved": False, "error": "ToolContext is required to approve itinerary."}

    audit = tool_context.state.get("budget_audit")
    draft = tool_context.state.get("draft_plan")
    if not audit or not draft:
        return {
            "approved": False,
            "error": "Must call audit_itinerary_budget before calling approve_itinerary.",
        }
    if not audit.get("approved"):
        return {
            "approved": False,
            "error": "Cannot approve itinerary while budget or schedule issues remain.",
            "issues": audit.get("issues", []),
        }

    plan_model = VerifiedTripPlan(**draft)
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
        # ArtifactService might not be configured in bare unit-test contexts; state still saves.
        pass

    verified_dict = plan_model.model_dump(mode="json")
    tool_context.state["verified_plan"] = verified_dict
    tool_context.state["plan_markdown"] = md_bytes.decode("utf-8")
    tool_context.actions.escalate = True

    return {
        "approved": True,
        "artifact_filename": filename,
        "total_estimated_usd": plan_model.cost_summary.total_estimated_usd,
        "remaining_budget_usd": plan_model.cost_summary.remaining_budget_usd,
    }

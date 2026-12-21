"""Stage 2 market scouting tools for flights, hotels, and destination activities."""

from __future__ import annotations

from datetime import date

from google.adk.tools import ToolContext

from voyage_gate.schemas import (
    ActivityOption,
    ActivitySearchResponse,
    ComfortTier,
    FlightOption,
    FlightSearchResponse,
    HotelOption,
    HotelSearchResponse,
)
from voyage_gate.tools.catalog import (
    HOTEL_TAX_RATE,
    compute_base_economy_roundtrip_usd,
    compute_rooms_required,
    estimate_route_metrics,
    get_season_info,
    resolve_destination,
    resolve_origin,
)


def search_flights(
    origin: str,
    destination: str,
    start_date: str,
    end_date: str,
    travelers: int,
    comfort_tier: ComfortTier = "standard",
    tool_context: ToolContext | None = None,
) -> FlightSearchResponse:
    """Search synthetic round-trip flight options for the route, dates, and group size.

    Args:
        origin: Origin city or IATA code (e.g. "SFO", "JFK").
        destination: Destination city (e.g. "Lisbon", "Tokyo").
        start_date: Departure date (YYYY-MM-DD).
        end_date: Return date (YYYY-MM-DD).
        travelers: Number of passengers.
        comfort_tier: Preferred comfort tier ("budget", "standard", or "luxury").
    """
    origin_hub = resolve_origin(origin)
    dest_profile = resolve_destination(destination)
    start_d = date.fromisoformat(start_date)
    _, season_mult, _ = get_season_info(dest_profile, start_d)
    dist_km, base_hours, _ = estimate_route_metrics(origin_hub, dest_profile)
    base_rt = compute_base_economy_roundtrip_usd(dist_km, season_mult)

    slug = f"{origin_hub.code.lower()}-{dest_profile.airport_code.lower()}"
    options = [
        FlightOption(
            flight_id=f"{slug}-econ-saver",
            airline="Horizon Connect Air",
            cabin="economy",
            stops=1 if dist_km > 1200 else 0,
            duration_hours_one_way=round(base_hours + (1.8 if dist_km > 1200 else 0.0), 1),
            price_per_person_usd=round(base_rt * 0.90, 2),
            total_group_price_usd=round(base_rt * 0.90 * travelers, 2),
            notes="Best value saver fare; carry-on included",
        ),
        FlightOption(
            flight_id=f"{slug}-econ-direct",
            airline="Pacific Meridian Airlines",
            cabin="economy",
            stops=0,
            duration_hours_one_way=base_hours,
            price_per_person_usd=round(base_rt * 1.05, 2),
            total_group_price_usd=round(base_rt * 1.05 * travelers, 2),
            notes="Direct schedule with 1 checked bag included",
        ),
        FlightOption(
            flight_id=f"{slug}-prem-econ",
            airline="Pacific Meridian Airlines",
            cabin="premium_economy",
            stops=0,
            duration_hours_one_way=base_hours,
            price_per_person_usd=round(base_rt * 1.55, 2),
            total_group_price_usd=round(base_rt * 1.55 * travelers, 2),
            notes="Extra legroom cabin, priority boarding, 2 bags",
        ),
        FlightOption(
            flight_id=f"{slug}-biz-flex",
            airline="AeroVista Flagship",
            cabin="business",
            stops=0,
            duration_hours_one_way=base_hours,
            price_per_person_usd=round(base_rt * 2.45, 2),
            total_group_price_usd=round(base_rt * 2.45 * travelers, 2),
            notes="Lie-flat suites, lounge access, flexible changes",
        ),
    ]

    preferred_cabin = {
        "budget": "economy",
        "standard": "economy",
        "luxury": "business",
    }.get(comfort_tier, "economy")
    options.sort(
        key=lambda f: (0 if f.cabin == preferred_cabin else 1, f.total_group_price_usd)
    )

    if tool_context is not None:
        tool_context.state["flight_candidates"] = [
            opt.model_dump(mode="json") for opt in options
        ]
    return FlightSearchResponse(
        route=f"{origin_hub.city} ({origin_hub.code}) -> {dest_profile.city} ({dest_profile.airport_code})",
        travelers=travelers,
        flights=options,
    )


def search_hotels(
    destination: str,
    start_date: str,
    end_date: str,
    travelers: int,
    comfort_tier: ComfortTier = "standard",
    tool_context: ToolContext | None = None,
) -> HotelSearchResponse:
    """Search synthetic hotel and lodging options with room count and tax included.

    Args:
        destination: Destination city name.
        start_date: Check-in date (YYYY-MM-DD).
        end_date: Check-out date (YYYY-MM-DD).
        travelers: Total guests in the party (determines rooms required at 2 guests/room).
        comfort_tier: Preferred comfort tier ("budget", "standard", or "luxury").
    """
    dest_profile = resolve_destination(destination)
    start_d = date.fromisoformat(start_date)
    end_d = date.fromisoformat(end_date)
    nights = max(1, (end_d - start_d).days)
    _, season_mult, _ = get_season_info(dest_profile, start_d)
    rooms = compute_rooms_required(travelers)
    tier: ComfortTier = (
        comfort_tier if comfort_tier in ("budget", "standard", "luxury") else "standard"
    )

    options: list[HotelOption] = []
    for spec in dest_profile.hotels:
        nightly = round(spec.base_nightly_usd * season_mult, 2)
        total_with_tax = round(nightly * rooms * nights * (1.0 + HOTEL_TAX_RATE), 2)
        spec_tier: ComfortTier = (
            spec.tier if spec.tier in ("budget", "standard", "luxury") else "standard"
        )
        options.append(
            HotelOption(
                hotel_id=spec.suffix_id,
                name=spec.name,
                neighborhood=spec.neighborhood,
                tier=spec_tier,
                stars=spec.stars,
                rooms_required=rooms,
                nightly_rate_per_room_usd=nightly,
                tax_rate_pct=round(HOTEL_TAX_RATE * 100, 1),
                total_stay_with_tax_usd=total_with_tax,
                amenities=list(spec.amenities),
            )
        )

    options.sort(key=lambda h: (0 if h.tier == tier else 1, h.total_stay_with_tax_usd))
    if tool_context is not None:
        tool_context.state["hotel_candidates"] = [
            h.model_dump(mode="json") for h in options
        ]
    return HotelSearchResponse(
        destination=dest_profile.city,
        nights=nights,
        rooms_required=rooms,
        hotels=options,
    )


def search_activities(
    destination: str,
    travelers: int = 2,
    interests: list[str] | None = None,
    max_price_per_person_usd: float | None = None,
    tool_context: ToolContext | None = None,
) -> ActivitySearchResponse:
    """Search curated sightseeing, food, nature, and cultural activities at a destination.

    Args:
        destination: Destination city name.
        travelers: Number of travelers for group pricing.
        interests: Optional list of preferred categories (e.g. ["culture", "food", "nature"]).
        max_price_per_person_usd: Optional cap on per-person ticket price.
    """
    dest_profile = resolve_destination(destination)
    wanted = {i.strip().lower() for i in (interests or []) if i.strip()}

    options: list[ActivityOption] = []
    for act in dest_profile.activities:
        if max_price_per_person_usd is not None and act.per_person_usd > max_price_per_person_usd:
            continue
        options.append(
            ActivityOption(
                activity_id=act.suffix_id,
                title=act.title,
                category=act.category,
                duration_hours=act.duration_hours,
                price_per_person_usd=act.per_person_usd,
                total_group_price_usd=round(act.per_person_usd * travelers, 2),
                highlights=act.highlights,
            )
        )

    options.sort(
        key=lambda a: (
            0 if (not wanted or a.category.lower() in wanted) else 1,
            a.price_per_person_usd,
        )
    )
    if tool_context is not None:
        tool_context.state["activity_candidates"] = [
            a.model_dump(mode="json") for a in options
        ]
    return ActivitySearchResponse(
        destination=dest_profile.city,
        travelers=travelers,
        activities=options,
    )

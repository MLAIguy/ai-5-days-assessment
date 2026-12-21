"""Unit tests for Phase 2 synthetic travel catalog, strict Pydantic tool schemas, and math."""

from typing import get_origin, get_type_hints

from google.adk.tools import FunctionTool
from pydantic import BaseModel

from voyage_gate.tools import (
    approve_itinerary,
    audit_itinerary_budget,
    check_destination_seasonality,
    evaluate_trip_feasibility,
    find_feasible_alternatives,
    place_reservation_hold,
    recall_traveler_preferences,
    save_traveler_preferences,
    search_activities,
    search_flights,
    search_hotels,
)
from voyage_gate.tools.catalog import compute_rooms_required, resolve_destination


def test_all_tools_wrap_cleanly_and_enforce_strict_pydantic_schemas() -> None:
    """Ensure every exported tool uses strict Pydantic schemas with zero loose dict annotations."""
    fns = [
        evaluate_trip_feasibility,
        find_feasible_alternatives,
        check_destination_seasonality,
        search_flights,
        search_hotels,
        search_activities,
        audit_itinerary_budget,
        approve_itinerary,
        save_traveler_preferences,
        recall_traveler_preferences,
        place_reservation_hold,
    ]
    for fn in fns:
        ft = FunctionTool(fn)
        decl = ft._get_declaration()
        assert decl is not None
        assert decl.name == fn.__name__

        hints = get_type_hints(fn)
        assert "return" in hints
        ret_type = hints["return"]
        assert isinstance(ret_type, type) and issubclass(ret_type, BaseModel), (
            f"{fn.__name__} return annotation must be a strict Pydantic BaseModel, got {ret_type}"
        )
        for param_name, param_type in hints.items():
            assert get_origin(param_type) is not dict and param_type is not dict, (
                f"{fn.__name__} parameter {param_name!r} uses loose dict typing: {param_type}"
            )


def test_multi_room_occupancy_math() -> None:
    assert compute_rooms_required(1) == 1
    assert compute_rooms_required(2) == 1
    assert compute_rooms_required(3) == 2
    assert compute_rooms_required(4) == 2
    assert compute_rooms_required(5) == 3


def test_feasible_classic_lisbon_trip() -> None:
    res = evaluate_trip_feasibility(
        origin="SFO",
        destination="Lisbon",
        start_date="2027-05-10",
        end_date="2027-05-16",
        travelers=2,
        total_budget_usd=4500.0,
        comfort_tier="standard",
    )
    assert res["feasible"] is True
    assert res["budget_feasible"] is True
    assert res["duration_feasible"] is True
    assert res["floor_breakdown"]["total_floor_usd"] < 4500.0
    assert res["headroom_usd"] > 0


def test_infeasible_budget_gate_paris_four_travelers() -> None:
    res = evaluate_trip_feasibility(
        origin="LAX",
        destination="Paris",
        start_date="2027-07-10",
        end_date="2027-07-17",
        travelers=4,
        total_budget_usd=2200.0,
        comfort_tier="standard",
    )
    assert res["feasible"] is False
    assert res["budget_feasible"] is False
    assert res["floor_breakdown"]["rooms_required"] == 2
    assert res["shortfall_usd"] > 1000.0
    assert len(res["alternatives"]) >= 2
    action_types = {a["action_type"] for a in res["alternatives"]}
    assert "increase_budget" in action_types


def test_infeasible_duration_long_haul_one_night() -> None:
    res = evaluate_trip_feasibility(
        origin="JFK",
        destination="Tokyo",
        start_date="2027-10-05",
        end_date="2027-10-06",  # 1 night for a ~14h flight!
        travelers=1,
        total_budget_usd=6000.0,
    )
    assert res["duration_feasible"] is False
    assert res["feasible"] is False
    assert res["recommended_min_nights"] >= 4


def test_arbitrary_unlisted_city_deterministic_fallback() -> None:
    dest = resolve_destination("Cartagena")
    assert dest.city == "Cartagena"
    flights = search_flights("MIA", "Cartagena", "2027-04-10", "2027-04-15", travelers=2)
    hotels = search_hotels("Cartagena", "2027-04-10", "2027-04-15", travelers=2)
    acts = search_activities("Cartagena", travelers=2, interests=["food", "culture"])
    assert len(flights["flights"]) == 4
    assert len(hotels["hotels"]) == 3
    assert len(acts["activities"]) >= 4


def test_seasonality_peak_vs_off_peak() -> None:
    peak = check_destination_seasonality("Tokyo", "2027-04-05")
    off = check_destination_seasonality("Tokyo", "2027-02-05")
    assert peak["season_label"] == "peak"
    assert off["season_label"] == "off_peak"
    assert peak["price_multiplier"] > off["price_multiplier"]

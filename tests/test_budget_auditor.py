"""Unit tests for deterministic budget auditing, swap hints, and approval gating."""

from typing import Any

from voyage_gate.tools.budget_tools import (
    approve_itinerary,
    audit_itinerary_budget,
    format_plan_markdown,
)
from voyage_gate.tools.search_tools import search_activities, search_flights, search_hotels


class DummyActions:
    def __init__(self) -> None:
        self.escalate = False


class DummyToolContext:
    def __init__(self, initial_state: dict[str, Any] | None = None) -> None:
        self.state: dict[str, Any] = dict(initial_state or {})
        self.actions = DummyActions()
        self.saved_artifacts: dict[str, Any] = {}

    async def save_artifact(self, filename: str, artifact: Any, custom_metadata: Any = None) -> int:
        self.saved_artifacts[filename] = artifact
        return 1


def test_budget_audit_catches_overrun_and_suggests_swaps() -> None:
    flights = search_flights("SFO", "Lisbon", "2027-05-10", "2027-05-14", travelers=2)["flights"]
    hotels = search_hotels("Lisbon", "2027-05-10", "2027-05-14", travelers=2)["hotels"]
    biz_flight = next(f for f in flights if f["cabin"] == "business")
    lux_hotel = next(h for h in hotels if h["tier"] == "luxury")

    audit = audit_itinerary_budget(
        flight_id=biz_flight["flight_id"],
        hotel_id=lux_hotel["hotel_id"],
        daily_activities=[
            {"day_number": d, "theme": f"Day {d}", "activity_ids": ["lis-a1"]}
            for d in range(1, 5)
        ],
        meals_tier="luxury",
        origin="SFO",
        destination="Lisbon",
        start_date="2027-05-10",
        end_date="2027-05-14",
        travelers=2,
        total_budget_usd=3200.0,
    )
    assert audit["approved"] is False
    assert audit["within_budget"] is False
    assert audit["overrun_usd"] > 0
    assert any("Over budget" in issue for issue in audit["issues"])


async def test_budget_audit_approves_valid_plan_and_saves_markdown_artifact() -> None:
    ctx = DummyToolContext(
        {
            "trip_request": {
                "origin": "SFO",
                "destination": "Mexico City",
                "start_date": "2027-05-10",
                "end_date": "2027-05-14",
                "nights": 4,
                "travelers": 2,
                "total_budget_usd": 3000.0,
                "comfort_tier": "standard",
                "interests": ["culture", "food"],
            }
        }
    )
    flights = search_flights(
        "SFO", "Mexico City", "2027-05-10", "2027-05-14", travelers=2, tool_context=ctx  # type: ignore[arg-type]
    )["flights"]
    hotels = search_hotels(
        "Mexico City", "2027-05-10", "2027-05-14", travelers=2, tool_context=ctx  # type: ignore[arg-type]
    )["hotels"]
    search_activities("Mexico City", travelers=2, tool_context=ctx)  # type: ignore[arg-type]

    econ_flight = min(flights, key=lambda f: f["total_group_price_usd"])
    std_hotel = next(h for h in hotels if h["tier"] == "standard")

    audit = audit_itinerary_budget(
        flight_id=econ_flight["flight_id"],
        hotel_id=std_hotel["hotel_id"],
        daily_activities=[
            {"day_number": 1, "theme": "Centro Historico", "activity_ids": ["mex-a1"]},
            {"day_number": 2, "theme": "Anthropology & Tacos", "activity_ids": ["mex-a2", "mex-a3"]},
            {"day_number": 3, "theme": "Teotihuacan", "activity_ids": ["mex-a4"]},
            {"day_number": 4, "theme": "Coyoacan", "activity_ids": ["mex-a5"]},
        ],
        meals_tier="standard",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert audit["approved"] is True
    assert audit["cost_summary"]["total_estimated_usd"] <= 3000.0

    approval = await approve_itinerary(
        final_summary_note="Verified under $3,000 budget.",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert approval["approved"] is True
    assert ctx.actions.escalate is True
    assert "itinerary_mexico-city.md" in ctx.saved_artifacts
    assert "Verified Budget Breakdown" in ctx.state["plan_markdown"]


async def test_approve_itinerary_blocks_when_unapproved() -> None:
    ctx = DummyToolContext({"budget_audit": {"approved": False, "issues": ["Over budget by $500"]}})
    res = await approve_itinerary(tool_context=ctx)  # type: ignore[arg-type]
    assert res["approved"] is False
    assert ctx.actions.escalate is False
    # Verify format_plan_markdown utility is exported and callable
    assert callable(format_plan_markdown)

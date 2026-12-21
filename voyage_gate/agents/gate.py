"""Custom ADK BaseAgent implementing the hard Stage 1 -> Stage 2 Feasibility Gate."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions

from voyage_gate.observability import current_session_id, get_tracer, log_structured
from voyage_gate.schemas import DayActivitySelection, VerifiedTripPlan
from voyage_gate.tools.budget_tools import audit_itinerary_budget, format_plan_markdown
from voyage_gate.tools.catalog import resolve_destination
from voyage_gate.tools.search_tools import search_activities, search_flights, search_hotels


def _ensure_deterministic_verified_plan(state: dict[str, Any]) -> None:
    """Safety net: if feasible trip finished loop without calling approve_itinerary, synthesize a valid budget-compliant plan."""
    if state.get("verified_plan"):
        return
    trip_req = state.get("trip_request")
    if not trip_req:
        return

    flights = state.get("flight_candidates") or [
        f.model_dump(mode="json")
        for f in search_flights(
            origin=trip_req["origin"],
            destination=trip_req["destination"],
            start_date=trip_req["start_date"],
            end_date=trip_req["end_date"],
            travelers=trip_req["travelers"],
            comfort_tier=trip_req.get("comfort_tier", "standard"),
        ).flights
    ]
    hotels = state.get("hotel_candidates") or [
        h.model_dump(mode="json")
        for h in search_hotels(
            destination=trip_req["destination"],
            start_date=trip_req["start_date"],
            end_date=trip_req["end_date"],
            travelers=trip_req["travelers"],
            comfort_tier=trip_req.get("comfort_tier", "standard"),
        ).hotels
    ]
    activities = state.get("activity_candidates") or [
        a.model_dump(mode="json")
        for a in search_activities(
            destination=trip_req["destination"],
            travelers=trip_req["travelers"],
            interests=trip_req.get("interests"),
        ).activities
    ]

    nights = int(trip_req.get("nights", 3))
    free_acts = [a for a in activities if a["total_group_price_usd"] == 0]
    paid_acts = [a for a in activities if a["total_group_price_usd"] > 0]
    ordered_acts = paid_acts + free_acts if paid_acts else activities

    combos = [
        (flights[0], hotels[0], trip_req.get("comfort_tier", "standard"), ordered_acts),
        (
            min(flights, key=lambda f: f["total_group_price_usd"]),
            min(hotels, key=lambda h: h["total_stay_with_tax_usd"]),
            "budget",
            free_acts or ordered_acts[:1],
        ),
    ]
    for fl, ho, m_tier, pool in combos:
        daily = []
        for d in range(1, nights + 1):
            chosen_ids = [pool[(d - 1) % len(pool)]["activity_id"]] if pool else []
            daily.append(
                DayActivitySelection(
                    day_number=d,
                    theme=f"Day {d} in {trip_req['destination']}",
                    activity_ids=chosen_ids,
                )
            )

        class _StateShim:
            def __init__(self, backing: dict[str, Any]) -> None:
                self.state = backing

        shim = _StateShim(state)
        audit = audit_itinerary_budget(
            flight_id=fl["flight_id"],
            hotel_id=ho["hotel_id"],
            daily_activities=daily,
            meals_tier=m_tier,
            tool_context=shim,  # type: ignore[arg-type]
        )
        if audit.approved and state.get("draft_plan"):
            plan_model = VerifiedTripPlan.model_validate(state["draft_plan"])
            slug = resolve_destination(plan_model.trip_request.destination).slug
            plan_model.artifact_filename = f"itinerary_{slug}.md"
            state["verified_plan"] = plan_model.model_dump(mode="json")
            state["plan_markdown"] = format_plan_markdown(plan_model)
            return


class FeasibilityGateAgent(BaseAgent):
    """Conditional ADK BaseAgent routing feasible trips to Scouting+Loop and infeasible trips to Recovery."""

    infeasible_agent: BaseAgent
    scouts_agent: BaseAgent
    planner_loop_agent: BaseAgent
    presenter_agent: BaseAgent

    def __init__(
        self,
        *,
        name: str = "feasibility_gate_orchestrator",
        infeasible_agent: BaseAgent,
        scouts_agent: BaseAgent,
        planner_loop_agent: BaseAgent,
        presenter_agent: BaseAgent,
    ) -> None:
        super().__init__(
            name=name,
            description="Routes workflow based on deterministic Stage 1 feasibility_report.",
            infeasible_agent=infeasible_agent,
            scouts_agent=scouts_agent,
            planner_loop_agent=planner_loop_agent,
            presenter_agent=presenter_agent,
            sub_agents=[
                infeasible_agent,
                scouts_agent,
                planner_loop_agent,
                presenter_agent,
            ],
        )

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        state = ctx.session.state
        if state.get("guardrail_blocked"):
            return

        report = state.get("feasibility_report") or {}
        is_feasible = bool(report.get("feasible", False))
        intended_branch = "feasible_planning_branch" if is_feasible else "infeasible_recovery_branch"

        tracer = get_tracer("voyage_gate.orchestrator")
        with tracer.start_as_current_span("orchestrator.feasibility_gate") as span:
            span.set_attribute("voyage_gate.session_id", current_session_id.get())
            span.set_attribute("intent.target_branch", intended_branch)
            span.set_attribute("gate.feasible", is_feasible)
            span.set_attribute("gate.budget_usd", float(report.get("budget_usd", 0.0)))
            floor = (report.get("floor_breakdown") or {}).get("total_floor_usd", 0.0)
            span.set_attribute("gate.floor_usd", float(floor))

        events_log = list(state.get("trace_events", []))
        events_log.append(
            {
                "type": "gate",
                "agent": self.name,
                "decision": intended_branch,
                "feasible": is_feasible,
            }
        )
        state["trace_events"] = events_log[-50:]
        log_structured(
            "feasibility_gate_routed",
            intended_branch=intended_branch,
            feasible=is_feasible,
            budget_usd=report.get("budget_usd"),
            floor_usd=floor,
        )

        if not is_feasible:
            async for event in self.infeasible_agent.run_async(ctx):
                yield event
            return

        async for event in self.scouts_agent.run_async(ctx):
            yield event

        async for event in self.planner_loop_agent.run_async(ctx):
            yield event

        had_plan = bool(state.get("verified_plan"))
        _ensure_deterministic_verified_plan(state)
        if not had_plan and state.get("verified_plan"):
            yield Event(
                author=self.name,
                actions=EventActions(
                    state_delta={
                        "verified_plan": state["verified_plan"],
                        "plan_markdown": state.get("plan_markdown", ""),
                    }
                ),
            )

        async for event in self.presenter_agent.run_async(ctx):
            yield event

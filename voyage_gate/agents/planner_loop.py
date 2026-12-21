"""Stage 2B: Iterative Itinerary Composer (Reasoning Tier) + Budget Auditor Loop & HITL Presenter."""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent
from google.adk.models.base_llm import BaseLlm

from voyage_gate.callbacks import (
    after_agent_outcome_callback,
    after_tool_telemetry,
    before_agent_intent_callback,
    before_model_guardrail,
    before_tool_guardrail,
)
from voyage_gate.tools import (
    approve_itinerary,
    audit_itinerary_budget,
    reservation_hold_tool,
)

COMPOSER_INSTRUCTION = """You are the VoyageGate Itinerary Composer (Senior Optimization Specialist).

Inputs from session state:
- Trip request: `{trip_request?}`
- Flight options: `{flight_scout_notes?}`
- Hotel options: `{hotel_scout_notes?}`
- Activity options: `{activity_scout_notes?}`
- Latest budget audit feedback (if retrying): `{budget_audit?}`

Instructions:
1. Pick one exact `flight_id`, one exact `hotel_id`, a `meals_tier` ("budget", "standard", or "luxury"), and 1-2 `activity_ids` per day for every day (`1..nights`) so that total cost stays strictly `<= total_budget_usd` and daily activity hours stay `<= 9h`.
2. If `{budget_audit?}` shows a previous overrun, apply its exact recommended cost-saving swap immediately (e.g., economy saver flight, budget/standard hotel, `meals_tier="budget"`, or free walking activities).
3. Output your proposed `flight_id`, `hotel_id`, `meals_tier`, and `daily_activities` list clearly for the Budget Auditor.
"""

AUDITOR_INSTRUCTION = """You are the VoyageGate Deterministic Budget & Schedule Auditor.

Review the Itinerary Composer's latest selection (`{composer_proposal?}`) against `{trip_request?}`:
1. You MUST call `audit_itinerary_budget` passing `flight_id`, `hotel_id`, `daily_activities`, and `meals_tier`.
   - Format each item in `daily_activities` as:
     `{"day_number": 1, "theme": "...", "activity_ids": ["..."]}` covering every day `1..nights`.
2. Check the returned `approved` field:
   - If `approved == True`: immediately call `approve_itinerary` with a short highlight note so the verified plan and Markdown artifact are saved and the loop exits cleanly.
   - If `approved == False`: DO NOT call `approve_itinerary`. State the exact `overrun_usd` and `issues` so the Itinerary Composer fixes them on the next iteration.
"""

PRESENTER_INSTRUCTION = """You are the VoyageGate Executive Travel Presenter & Reservation Coordinator.

Present the approved, budget-verified travel plan from `{verified_plan?}` clearly and concisely:
1. If the user explicitly asked to **book, reserve, or place a 24-hour reservation hold** on the itinerary, invoke `place_reservation_hold` with `destination`, `flight_id`, `hotel_id`, and `total_committed_usd` from `{verified_plan?}` (this triggers a mandatory Human-in-the-Loop confirmation stop before locking any commitment). Do NOT call `place_reservation_hold` unless the user explicitly requested a hold or booking.
2. **Feasibility & Budget Verdict:** Confirm the trip is feasible and verified within the user's budget cap, stating Total Estimated Cost vs. Budget and Remaining Cushion.
3. **Itemized Cost Breakdown:** List Round-Trip Flights, Hotel & Taxes (including rooms count), Meals & Local Transit, and Scheduled Activities.
4. **Day-by-Day Highlights:** Summarize each day's theme and scheduled activities.
5. Mention that the full itinerary artifact has been saved and they can ask to refine any detail or place a 24-hour reservation hold anytime.
"""


def build_budget_audit_loop_agent(
    *,
    composer_model: str | BaseLlm,
    auditor_model: str | BaseLlm,
    max_iterations: int = 3,
) -> LoopAgent:
    """Create the Planner (`high` reasoning model) + Deterministic Budget Auditor (`medium` model) LoopAgent."""
    composer = LlmAgent(
        name="itinerary_composer_agent",
        model=composer_model,
        description="Drafts or refines flight, hotel, and daily activity selections to fit budget.",
        instruction=COMPOSER_INSTRUCTION,
        output_key="composer_proposal",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
    )

    auditor = LlmAgent(
        name="budget_auditor_agent",
        model=auditor_model,
        description="Runs deterministic budget and schedule verification and escalates once approved.",
        instruction=AUDITOR_INSTRUCTION,
        tools=[audit_itinerary_budget, approve_itinerary],
        output_key="auditor_verdict",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

    return LoopAgent(
        name="budget_audit_loop",
        description="Iteratively composes and audits the itinerary until total cost is verified <= budget.",
        sub_agents=[composer, auditor],
        max_iterations=max_iterations,
    )


def build_final_presenter_agent(model: str | BaseLlm) -> LlmAgent:
    """Create the final narrative presenter with Human-in-the-Loop `place_reservation_hold` support."""
    return LlmAgent(
        name="final_presenter_agent",
        model=model,
        description="Presents verified travel plans and manages HITL-gated reservation holds.",
        instruction=PRESENTER_INSTRUCTION,
        tools=[reservation_hold_tool],
        output_key="final_response",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

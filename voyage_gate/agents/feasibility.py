"""Stage 1: Feasibility Evaluator (Standard Tier) and Infeasible Recovery Advisor (Reasoning Tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from voyage_gate.callbacks import (
    after_agent_outcome_callback,
    after_tool_telemetry,
    before_agent_intent_callback,
    before_model_guardrail,
    before_tool_guardrail,
)
from voyage_gate.tools import (
    check_destination_seasonality,
    evaluate_trip_feasibility,
    find_feasible_alternatives,
)

FEASIBILITY_INSTRUCTION = """You are the Deterministic Feasibility Gate Evaluator for VoyageGate.

Using the normalized trip parameters from `{normalized_intake?}`:
1. You MUST call `evaluate_trip_feasibility` with the exact `origin`, `destination`, `start_date`, `end_date`, `travelers`, `total_budget_usd`, `comfort_tier`, and `interests`.
2. Call `check_destination_seasonality` for `destination` and `start_date`.
3. Briefly state in 1-2 sentences whether `feasible` is True or False, citing the exact `total_floor_usd` vs `budget_usd` and any seasonal note. Do not generate a full itinerary here.
"""

INFEASIBLE_ADVISOR_INSTRUCTION = """You are the VoyageGate Feasibility Advisor (Senior Reasoning Specialist).
The requested trip did NOT pass Stage 1 feasibility verification.

Review the structured feasibility report in session state (`evaluate_trip_feasibility` results).
If `alternatives` were not yet retrieved, call `find_feasible_alternatives`.

Present a clear, empathetic, numbers-grounded response to the traveler:
1. **Feasibility Verdict (Not Feasible Yet):** Clearly explain the exact bottleneck:
   - If budget is short: itemize minimum round-trip flights, minimum hotel cost (noting number of rooms required), and minimum daily meals/local transit vs. their target budget, and state the exact dollar shortfall.
   - If trip duration is too short for the flight distance: state the one-way flight hours and recommended minimum nights.
2. **How to Make This Trip Feasible:** Present the concrete, pre-verified alternatives from the tool (realistic target budget, off-peak/duration adjustment, or alternative destinations that fit their exact budget right now).
3. Invite them to click an adjustment or tell you which option they prefer.
"""


def build_feasibility_agent(model: str | BaseLlm) -> LlmAgent:
    """Create Stage 1 Feasibility Evaluator LlmAgent (`medium` complexity tier)."""
    return LlmAgent(
        name="feasibility_evaluator_agent",
        model=model,
        description="Evaluates budget floor, multi-room lodging math, transit time, and seasonality.",
        instruction=FEASIBILITY_INSTRUCTION,
        tools=[evaluate_trip_feasibility, check_destination_seasonality],
        output_key="feasibility_summary",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )


def build_infeasible_advisor_agent(model: str | BaseLlm) -> LlmAgent:
    """Create the recovery advisor invoked when a trip fails the Feasibility Gate (`high` reasoning tier)."""
    return LlmAgent(
        name="infeasible_advisor_agent",
        model=model,
        description="Synthesizes multi-constraint trade-offs and proposes pre-verified feasible alternatives.",
        instruction=INFEASIBLE_ADVISOR_INSTRUCTION,
        tools=[find_feasible_alternatives],
        output_key="final_response",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

"""Stage 0: Intake & Traveler Memory Agent (Low-Complexity Fast Model Tier)."""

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
from voyage_gate.tools import recall_traveler_preferences, save_traveler_preferences

INTAKE_INSTRUCTION = """You are the Intake & Traveler Memory Specialist for VoyageGate.

Your job on every turn:
1. Call `recall_traveler_preferences` first to check saved home airport, comfort tier, or activity interests.
2. Parse the user's message (and merge with any prior `trip_request` in the conversation if the user is making a follow-up adjustment such as changing budget, dates, or destination, or requesting a reservation hold).
3. Extract complete, concrete parameters:
   - `origin` (default to recalled `home_origin` or "SFO" if omitted)
   - `destination`
   - `start_date` and `end_date` in YYYY-MM-DD format (if only nights or month are given, choose concrete upcoming dates starting on the 10th of that month, or 30 days from 2027-05-10 if unspecified)
   - `travelers` (integer >= 1, default 2 if omitted)
   - `total_budget_usd` (number > 0; if the user did not state a budget, assume a sensible reference budget of $2,000 per traveler and note that assumption clearly)
   - `comfort_tier` ("budget", "standard", or "luxury"; default to recalled `preferred_tier` or "standard")
   - `interests` (list of categories like ["culture", "food", "nature"])
4. Call `save_traveler_preferences` to persist the user's `home_origin`, `preferred_tier`, `interests`, and `evaluated_destination`.
5. Output a concise one-paragraph summary listing all normalized parameters (and noting whether the user explicitly asked to place a reservation hold) so downstream agents can execute accurately. Do NOT invent prices or itineraries yet.
"""


def build_intake_agent(model: str | BaseLlm) -> LlmAgent:
    """Create the Intake & Memory LlmAgent (assigned `low` complexity fast model tier)."""
    return LlmAgent(
        name="intake_and_memory_agent",
        model=model,
        description="Extracts normalized trip specifications and manages persistent user travel preferences.",
        instruction=INTAKE_INSTRUCTION,
        tools=[recall_traveler_preferences, save_traveler_preferences],
        output_key="normalized_intake",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

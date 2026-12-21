"""Stage 2A: Parallel Market Scouts (Low-Complexity High-Throughput Fast Model Tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent
from google.adk.models.base_llm import BaseLlm

from voyage_gate.callbacks import (
    after_agent_outcome_callback,
    after_tool_telemetry,
    before_agent_intent_callback,
    before_model_guardrail,
    before_tool_guardrail,
)
from voyage_gate.tools import search_activities, search_flights, search_hotels


def build_market_scouts_agent(model: str | BaseLlm) -> ParallelAgent:
    """Build a ParallelAgent that concurrently scouts flights, hotels, and activities."""
    flight_scout = LlmAgent(
        name="flight_scout_agent",
        model=model,
        description="Searches round-trip flight options for the verified trip request.",
        instruction=(
            "Call `search_flights` once using the trip specs in `{trip_request?}` "
            "(origin, destination, start_date, end_date, travelers, comfort_tier). "
            "Summarize the best saver and nonstop flight IDs and group prices in 2 bullet points."
        ),
        tools=[search_flights],
        output_key="flight_scout_notes",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

    hotel_scout = LlmAgent(
        name="hotel_scout_agent",
        model=model,
        description="Searches hotel options with room occupancy and tax totals.",
        instruction=(
            "Call `search_hotels` once using the trip specs in `{trip_request?}` "
            "(destination, start_date, end_date, travelers, comfort_tier). "
            "Summarize the hotel IDs, tiers, rooms required, and total stay prices with tax."
        ),
        tools=[search_hotels],
        output_key="hotel_scout_notes",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

    activity_scout = LlmAgent(
        name="activity_scout_agent",
        model=model,
        description="Searches curated local activities aligned with traveler interests.",
        instruction=(
            "Call `search_activities` once using `destination`, `travelers`, and `interests` "
            "from `{trip_request?}`. List the returned activity IDs, durations, and group prices."
        ),
        tools=[search_activities],
        output_key="activity_scout_notes",
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_agent_outcome_callback,
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_telemetry,
    )

    return ParallelAgent(
        name="market_scouts_parallel",
        description="Concurrently scouts synthetic flights, hotels, and destination activities.",
        sub_agents=[flight_scout, hotel_scout, activity_scout],
    )

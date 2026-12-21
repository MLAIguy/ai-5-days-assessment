"""Traveler preference persistence tools backed by user-scoped state and async MemoryService."""

from __future__ import annotations

from google.adk.tools import ToolContext

from voyage_gate.memory import schedule_preference_memory_indexing
from voyage_gate.privacy import redact_pii, sanitize_value
from voyage_gate.schemas import (
    ComfortTier,
    PreferenceRecallResponse,
    PreferenceSaveResponse,
    TravelerPreferencesData,
)


async def save_traveler_preferences(
    home_origin: str | None = None,
    preferred_tier: ComfortTier | None = None,
    interests: list[str] | None = None,
    evaluated_destination: str | None = None,
    tool_context: ToolContext | None = None,
) -> PreferenceSaveResponse:
    """Persist PII-sanitized traveler preferences and schedule non-blocking memory indexing.

    Args:
        home_origin: Traveler's usual departure city or airport code.
        preferred_tier: Preferred comfort tier ("budget", "standard", or "luxury").
        interests: Preferred activity categories (e.g. ["food", "culture"]).
        evaluated_destination: Optional destination evaluated in this turn.
    """
    if tool_context is None:
        return PreferenceSaveResponse(saved=False, reason="No tool_context provided")

    if home_origin:
        clean_origin, _ = redact_pii(home_origin.strip())
        tool_context.state["user:home_origin"] = clean_origin
    if preferred_tier in ("budget", "standard", "luxury"):
        tool_context.state["user:preferred_tier"] = preferred_tier
    if interests:
        cleaned = [str(sanitize_value(i.strip().lower())) for i in interests if i.strip()]
        if cleaned:
            tool_context.state["user:interests"] = cleaned
    if evaluated_destination:
        history = list(tool_context.state.get("user:past_destinations", []))
        city, _ = redact_pii(evaluated_destination.strip().title())
        if city not in history:
            history.append(city)
        tool_context.state["user:past_destinations"] = history[-10:]

    prefs = TravelerPreferencesData(
        home_origin=tool_context.state.get("user:home_origin"),
        preferred_tier=tool_context.state.get("user:preferred_tier"),
        interests=list(tool_context.state.get("user:interests", [])),
        past_destinations=list(tool_context.state.get("user:past_destinations", [])),
    )

    # Dispatch long-term Memory Bank indexing asynchronously outside the critical request flow
    summary = (
        f"Traveler preferences: home_origin={prefs.home_origin}, "
        f"preferred_tier={prefs.preferred_tier}, interests={prefs.interests}, "
        f"past_destinations={prefs.past_destinations}"
    )
    user_id = getattr(tool_context, "user_id", None) or "traveler"
    session_obj = getattr(tool_context, "session", None)
    app_name = getattr(session_obj, "app_name", None) or "voyage_gate"
    bg_task = schedule_preference_memory_indexing(
        app_name=app_name,
        user_id=str(user_id),
        summary_text=summary,
    )

    return PreferenceSaveResponse(
        saved=True,
        background_consolidation_scheduled=bg_task is not None,
        preferences=prefs,
    )


async def recall_traveler_preferences(
    query: str = "travel preferences",
    tool_context: ToolContext | None = None,
) -> PreferenceRecallResponse:
    """Recall saved user-scoped travel preferences and PII-scrubbed long-term session memories.

    Args:
        query: Search query for long-term memory lookup.
    """
    if tool_context is None:
        return PreferenceRecallResponse()

    clean_query, _ = redact_pii(query)
    prefs = TravelerPreferencesData(
        home_origin=tool_context.state.get("user:home_origin"),
        preferred_tier=tool_context.state.get("user:preferred_tier"),
        interests=list(tool_context.state.get("user:interests", [])),
        past_destinations=list(tool_context.state.get("user:past_destinations", [])),
    )

    memory_snippets: list[str] = []
    try:
        mem_res = await tool_context.search_memory(query=clean_query)
        for entry in getattr(mem_res, "memories", [])[:3]:
            content = getattr(entry, "content", None)
            if content and getattr(content, "parts", None):
                texts = [p.text for p in content.parts if getattr(p, "text", None)]
                if texts:
                    scrubbed, _ = redact_pii(" ".join(texts))
                    memory_snippets.append(scrubbed)
    except (ValueError, RuntimeError, AttributeError):
        pass

    return PreferenceRecallResponse(
        preferences=prefs,
        memories=memory_snippets,
    )

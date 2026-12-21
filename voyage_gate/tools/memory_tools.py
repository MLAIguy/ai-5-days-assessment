"""Traveler preference persistence tools backed by ADK user-scoped state and MemoryService."""

from __future__ import annotations

from typing import Any

from google.adk.tools import ToolContext


async def save_traveler_preferences(
    home_origin: str | None = None,
    preferred_tier: str | None = None,
    interests: list[str] | None = None,
    evaluated_destination: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Persist user-scoped travel preferences across sessions.

    Args:
        home_origin: Traveler's usual departure city or airport code.
        preferred_tier: Preferred comfort tier ("budget", "standard", or "luxury").
        interests: Preferred activity categories (e.g. ["food", "culture"]).
        evaluated_destination: Optional destination evaluated in this turn.
    """
    if tool_context is None:
        return {"saved": False, "reason": "No tool_context provided"}

    if home_origin:
        tool_context.state["user:home_origin"] = home_origin.strip()
    if preferred_tier in ("budget", "standard", "luxury"):
        tool_context.state["user:preferred_tier"] = preferred_tier
    if interests:
        cleaned = [i.strip().lower() for i in interests if i.strip()]
        if cleaned:
            tool_context.state["user:interests"] = cleaned
    if evaluated_destination:
        history = list(tool_context.state.get("user:past_destinations", []))
        city = evaluated_destination.strip().title()
        if city not in history:
            history.append(city)
        tool_context.state["user:past_destinations"] = history[-10:]

    return {
        "saved": True,
        "preferences": {
            "home_origin": tool_context.state.get("user:home_origin"),
            "preferred_tier": tool_context.state.get("user:preferred_tier"),
            "interests": tool_context.state.get("user:interests", []),
            "past_destinations": tool_context.state.get("user:past_destinations", []),
        },
    }


async def recall_traveler_preferences(
    query: str = "travel preferences",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Recall saved user-scoped travel preferences and relevant past session memories.

    Args:
        query: Search query for long-term memory lookup.
    """
    if tool_context is None:
        return {"preferences": {}, "memories": []}

    prefs = {
        "home_origin": tool_context.state.get("user:home_origin"),
        "preferred_tier": tool_context.state.get("user:preferred_tier"),
        "interests": tool_context.state.get("user:interests", []),
        "past_destinations": tool_context.state.get("user:past_destinations", []),
    }

    memory_snippets: list[str] = []
    try:
        mem_res = await tool_context.search_memory(query=query)
        for entry in getattr(mem_res, "memories", [])[:3]:
            content = getattr(entry, "content", None)
            if content and getattr(content, "parts", None):
                texts = [p.text for p in content.parts if getattr(p, "text", None)]
                if texts:
                    memory_snippets.append(" ".join(texts))
    except (ValueError, RuntimeError):
        # MemoryService is optional in standalone unit tests
        pass

    return {
        "preferences": prefs,
        "memories": memory_snippets,
    }

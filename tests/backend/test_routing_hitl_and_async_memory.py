"""Tests for complexity-based model routing, HITL confirmation stops, and async memory."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from unittest.mock import patch

from google.adk.models import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from google.genai.errors import APIError

from voyage_gate.agent import build_voyage_gate_agent
from voyage_gate.memory import (
    drain_background_memory_tasks,
    schedule_session_memory_consolidation,
)
from voyage_gate.model_router import ResilientGemini
from voyage_gate.tools.booking_tools import place_reservation_hold, reservation_hold_tool


def test_agent_graph_assigns_distinct_models_by_task_complexity() -> None:
    """Verify sub-agents route across low, medium, and high complexity Gemini tiers."""
    root = build_voyage_gate_agent()
    intake = root.sub_agents[0]
    feasibility = root.sub_agents[1]
    gate = root.sub_agents[2]

    assert isinstance(intake.model, ResilientGemini)
    assert intake.model.complexity_tier == "low"

    assert isinstance(feasibility.model, ResilientGemini)
    assert feasibility.model.complexity_tier == "medium"

    assert isinstance(gate.infeasible_agent.model, ResilientGemini)
    assert gate.infeasible_agent.model.complexity_tier == "high"

    composer = gate.planner_loop_agent.sub_agents[0]
    auditor = gate.planner_loop_agent.sub_agents[1]
    assert isinstance(composer.model, ResilientGemini)
    assert composer.model.complexity_tier == "high"
    assert isinstance(auditor.model, ResilientGemini)
    assert auditor.model.complexity_tier == "medium"

    tier_models = {
        intake.model.model,
        feasibility.model.model,
        composer.model.model,
    }
    assert len(tier_models) == 3


async def test_resilient_gemini_falls_back_on_endpoint_404() -> None:
    """Verify ResilientGemini degrades gracefully to fallback_models when primary 404s."""
    attempted_models: list[str] = []

    async def fake_generate(self: Gemini, llm_request: LlmRequest, stream: bool = False):
        attempted_models.append(self.model)
        if self.model == "unavailable-regional-model":
            raise APIError(404, {"error": {"message": "Model not found on global endpoint"}})
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part.from_text(text="Fallback OK")]),
            partial=False,
        )

    resilient = ResilientGemini(
        model="unavailable-regional-model",
        complexity_tier="high",
        fallback_models=("gemini-4-hydrogen",),
    )
    req = LlmRequest(
        model="unavailable-regional-model",
        contents=[types.Content(role="user", parts=[types.Part.from_text(text="Hello")])],
    )
    with patch.object(Gemini, "generate_content_async", fake_generate):
        outputs = [resp async for resp in resilient.generate_content_async(req)]

    assert attempted_models == ["unavailable-regional-model", "gemini-4-hydrogen"]
    assert outputs[0].content.parts[0].text == "Fallback OK"


class _DummyConfirmation:
    def __init__(self, confirmed: bool) -> None:
        self.confirmed = confirmed


class _DummyActions:
    def __init__(self) -> None:
        self.skip_summarization = False


class _DummyHitlContext:
    def __init__(self, confirmation: _DummyConfirmation | None = None) -> None:
        self.tool_confirmation = confirmation
        self.actions = _DummyActions()
        self.state: dict[str, Any] = {}
        self.requested_hint: str | None = None
        self.requested_payload: dict[str, Any] | None = None

    def request_confirmation(self, *, hint: str, payload: dict[str, Any]) -> None:
        self.requested_hint = hint
        self.requested_payload = payload


def test_human_in_the_loop_reservation_hold_confirmation_lifecycle() -> None:
    """Verify reservation_hold_tool pauses for confirmation before committing state."""
    assert reservation_hold_tool._require_confirmation is True

    # 1. Initial invocation -> pauses execution and requests human confirmation
    ctx_pending = _DummyHitlContext(confirmation=None)
    pending_res = place_reservation_hold(
        destination="Lisbon",
        flight_id="sfo-lis-econ-saver",
        hotel_id="lis-s2",
        total_committed_usd=3180.50,
        tool_context=ctx_pending,  # type: ignore[arg-type]
    )
    assert pending_res.status == "pending_confirmation"
    assert pending_res.hold_reference is None
    assert ctx_pending.requested_hint is not None
    assert "3,180.50" in ctx_pending.requested_hint
    assert ctx_pending.actions.skip_summarization is True
    assert "reservation_hold" not in ctx_pending.state

    # 2. Traveler declines confirmation -> rejected without state mutation
    ctx_rejected = _DummyHitlContext(confirmation=_DummyConfirmation(confirmed=False))
    rejected_res = place_reservation_hold(
        destination="Lisbon",
        flight_id="sfo-lis-econ-saver",
        hotel_id="lis-s2",
        total_committed_usd=3180.50,
        tool_context=ctx_rejected,  # type: ignore[arg-type]
    )
    assert rejected_res.status == "rejected"
    assert "reservation_hold" not in ctx_rejected.state

    # 3. Traveler approves confirmation -> hold reference committed to state
    ctx_approved = _DummyHitlContext(confirmation=_DummyConfirmation(confirmed=True))
    approved_res = place_reservation_hold(
        destination="Lisbon",
        flight_id="sfo-lis-econ-saver",
        hotel_id="lis-s2",
        total_committed_usd=3180.50,
        tool_context=ctx_approved,  # type: ignore[arg-type]
    )
    assert approved_res.status == "confirmed"
    assert approved_res.hold_reference is not None
    assert approved_res.hold_reference.startswith("VG-HOLD-")
    assert ctx_approved.state["reservation_hold"]["hold_reference"] == approved_res.hold_reference


async def test_memory_consolidation_runs_as_non_blocking_background_task() -> None:
    """Verify schedule_session_memory_consolidation returns immediately and scrubs PII."""
    persisted_sessions: list[Any] = []

    class _SlowMemoryService:
        async def add_session_to_memory(self, session: Any) -> None:
            await asyncio.sleep(0.15)
            persisted_sessions.append(session)

    class _FakeSession:
        def __init__(self) -> None:
            self.id = "sess-async-mem"
            self.state = {"contact": "secret.user@example.com"}
            self.events = [
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text="My SSN is 123-45-6789")],
                )
            ]

    start = time.perf_counter()
    task = schedule_session_memory_consolidation(
        _FakeSession(),
        memory_service=_SlowMemoryService(),  # type: ignore[arg-type]
    )
    dispatch_ms = (time.perf_counter() - start) * 1000.0

    # Must return immediately without awaiting the 150ms consolidation sleep
    assert task is not None
    assert dispatch_ms < 25.0
    assert len(persisted_sessions) == 0

    await drain_background_memory_tasks()
    assert len(persisted_sessions) == 1
    saved = persisted_sessions[0]
    assert saved.state["contact"] == "[REDACTED_EMAIL]"
    assert "[REDACTED_SSN]" in saved.events[0].parts[0].text

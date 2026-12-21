"""Root ADK agent definition, strategic model routing, and Runner factory for VoyageGate.

Exports `root_agent` and `app` at module top level so `agents-cli`, `adk web`, and
`adk eval` discover them natively.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from google.adk.agents import SequentialAgent
from google.adk.apps import App
from google.adk.artifacts import InMemoryArtifactService
from google.adk.memory import InMemoryMemoryService
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

from voyage_gate.agents import (
    FeasibilityGateAgent,
    build_budget_audit_loop_agent,
    build_feasibility_agent,
    build_final_presenter_agent,
    build_infeasible_advisor_agent,
    build_intake_agent,
    build_market_scouts_agent,
)
from voyage_gate.callbacks import (
    after_pipeline_memory_callback,
    before_agent_intent_callback,
)
from voyage_gate.config import get_settings
from voyage_gate.memory import get_shared_memory_service
from voyage_gate.model_router import ModelRouter
from voyage_gate.observability import init_observability


def build_voyage_gate_agent(
    model: str | BaseLlm | None = None,
    router: ModelRouter | None = None,
) -> SequentialAgent:
    """Construct the full VoyageGate multi-agent pipeline with task-complexity model routing."""
    init_observability()
    model_router = router or ModelRouter(override_model=model)

    # Low complexity (fast tier): structured intake & high-concurrency parallel scouts
    fast_llm = model_router.for_complexity("low")
    # Medium complexity (standard tier): deterministic tool execution & formatting
    standard_llm = model_router.for_complexity("medium")
    # High complexity (reasoning tier): multi-constraint optimization & recovery trade-offs
    reasoning_llm = model_router.for_complexity("high")

    intake = build_intake_agent(fast_llm)
    feasibility = build_feasibility_agent(standard_llm)
    gate = FeasibilityGateAgent(
        infeasible_agent=build_infeasible_advisor_agent(reasoning_llm),
        scouts_agent=build_market_scouts_agent(fast_llm),
        planner_loop_agent=build_budget_audit_loop_agent(
            composer_model=reasoning_llm,
            auditor_model=standard_llm,
            max_iterations=3,
        ),
        presenter_agent=build_final_presenter_agent(standard_llm),
    )

    return SequentialAgent(
        name="voyage_gate_coordinator",
        description=(
            "Feasibility-first travel planning pipeline with complexity-tiered model routing, "
            "active PII redaction, HITL reservation holds, and non-blocking memory consolidation."
        ),
        sub_agents=[intake, feasibility, gate],
        before_agent_callback=before_agent_intent_callback,
        after_agent_callback=after_pipeline_memory_callback,
    )


@dataclass
class VoyageGateRuntime:
    """Bundled ADK Runner plus Session, Memory, and Artifact services."""

    runner: Runner
    session_service: InMemorySessionService
    memory_service: InMemoryMemoryService
    artifact_service: InMemoryArtifactService


def create_runtime(model: str | BaseLlm | None = None) -> VoyageGateRuntime:
    """Create a configured ADK Runner with Session, Memory, and Artifact services."""
    settings = get_settings()
    session_service = InMemorySessionService()
    memory_service = get_shared_memory_service()
    artifact_service = InMemoryArtifactService()
    agent = build_voyage_gate_agent(model=model)
    runner = Runner(
        app_name=settings.app_name,
        agent=agent,
        session_service=session_service,
        memory_service=memory_service,
        artifact_service=artifact_service,
    )
    return VoyageGateRuntime(
        runner=runner,
        session_service=session_service,
        memory_service=memory_service,
        artifact_service=artifact_service,
    )


if (
    os.environ.get("GOOGLE_CLOUD_PROJECT")
    and not os.environ.get("GEMINI_API_KEY")
    and not os.environ.get("GOOGLE_API_KEY")
):
    os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "true")
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")

root_agent = build_voyage_gate_agent()

app = App(
    root_agent=root_agent,
    name="voyage_gate",
)

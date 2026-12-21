"""Root ADK agent definition and Runner factory for VoyageGate.

Exports `root_agent` at module top level so `adk web` and `adk eval` discover it natively.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from google.adk.agents import SequentialAgent
from google.adk.apps import App
from google.adk.artifacts import InMemoryArtifactService
from google.adk.memory import InMemoryMemoryService
from google.adk.models import Gemini
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from voyage_gate.agents import (
    FeasibilityGateAgent,
    build_budget_audit_loop_agent,
    build_feasibility_agent,
    build_final_presenter_agent,
    build_infeasible_advisor_agent,
    build_intake_agent,
    build_market_scouts_agent,
)
from voyage_gate.config import get_settings
from voyage_gate.observability import init_observability


def build_voyage_gate_agent(model: str | BaseLlm | None = None) -> SequentialAgent:
    """Construct the full VoyageGate multi-agent pipeline."""
    init_observability()
    if model is not None:
        resolved_model: str | BaseLlm = model
    else:
        resolved_model = Gemini(
            model=get_settings().model_name,
            retry_options=types.HttpRetryOptions(attempts=3),
        )

    intake = build_intake_agent(resolved_model)
    feasibility = build_feasibility_agent(resolved_model)
    gate = FeasibilityGateAgent(
        infeasible_agent=build_infeasible_advisor_agent(resolved_model),
        scouts_agent=build_market_scouts_agent(resolved_model),
        planner_loop_agent=build_budget_audit_loop_agent(resolved_model, max_iterations=3),
        presenter_agent=build_final_presenter_agent(resolved_model),
    )

    return SequentialAgent(
        name="voyage_gate_coordinator",
        description=(
            "Feasibility-first travel planning pipeline: Intake & Memory -> "
            "Deterministic Feasibility Gate -> (Infeasible Recovery OR Parallel Scouts + Budget-Audited Loop)."
        ),
        sub_agents=[intake, feasibility, gate],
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
    memory_service = InMemoryMemoryService()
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


# Enable Gemini Enterprise / Vertex AI automatically when deployed on Google Cloud
if os.environ.get("GOOGLE_CLOUD_PROJECT") and not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
    os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "true")
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")

root_agent = build_voyage_gate_agent()

app = App(
    root_agent=root_agent,
    name="voyage_gate",
)

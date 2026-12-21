"""Custom Web UI and REST API routes for VoyageGate Travel Planner."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from google.adk.events import Event, EventActions
from google.adk.memory import InMemoryMemoryService
from google.adk.runners import Runner
from google.genai import types
from pydantic import BaseModel, Field

from voyage_gate.agents.gate import _ensure_deterministic_verified_plan
from voyage_gate.app_utils import services
from voyage_gate.config import ensure_genai_env_configured, get_settings
from voyage_gate.observability import current_session_id, get_span_exporter, get_tracer
from voyage_gate.schemas import ComfortTier, TripRequest
from voyage_gate.tools.catalog import ORIGIN_HUBS, list_curated_destinations
from voyage_gate.tools.feasibility_tools import evaluate_trip_feasibility

STATIC_DIR = Path(__file__).resolve().parent / "static"

_MEMORY_SERVICE = InMemoryMemoryService()


class PlanFormPayload(BaseModel):
    """Structured trip form submission from the Web UI."""

    session_id: str | None = None
    user_id: str = Field(default="web-traveler", min_length=1)
    origin: str = Field(..., min_length=2)
    destination: str = Field(..., min_length=2)
    start_date: str = Field(..., description="YYYY-MM-DD")
    end_date: str = Field(..., description="YYYY-MM-DD")
    travelers: int = Field(default=2, ge=1, le=20)
    total_budget_usd: float = Field(..., gt=0)
    comfort_tier: ComfortTier = "standard"
    interests: list[str] = Field(default_factory=lambda: ["culture", "food"])
    notes: str | None = None


class ChatTurnPayload(BaseModel):
    """Conversational follow-up message in an active Web UI session."""

    session_id: str | None = None
    user_id: str = Field(default="web-traveler", min_length=1)
    message: str = Field(..., min_length=1)


def _format_form_as_prompt(payload: PlanFormPayload) -> str:
    interests_str = ", ".join(payload.interests) if payload.interests else "general sightseeing"
    base = (
        f"Evaluate trip feasibility and build a budget-verified plan if feasible:\n"
        f"- Origin: {payload.origin}\n"
        f"- Destination: {payload.destination}\n"
        f"- Dates: {payload.start_date} to {payload.end_date}\n"
        f"- Travelers: {payload.travelers}\n"
        f"- Total Group Budget: ${payload.total_budget_usd:,.2f} USD\n"
        f"- Preferred Comfort Tier: {payload.comfort_tier}\n"
        f"- Interests: {interests_str}"
    )
    if payload.notes and payload.notes.strip():
        base += f"\n- Additional Notes: {payload.notes.strip()}"
    return base


def _run_offline_deterministic_fallback(
    req: TripRequest,
    state: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic fallback used only when no Gemini/Vertex credentials are configured."""
    class _Shim:
        def __init__(self, s: dict[str, Any]) -> None:
            self.state = s

    shim = _Shim(state)
    report = evaluate_trip_feasibility(
        origin=req.origin,
        destination=req.destination,
        start_date=req.start_date.isoformat(),
        end_date=req.end_date.isoformat(),
        travelers=req.travelers,
        total_budget_usd=req.total_budget_usd,
        comfort_tier=req.comfort_tier,
        interests=req.interests,
        tool_context=shim,  # type: ignore[arg-type]
    )
    steps: list[dict[str, Any]] = [
        {
            "agent": "feasibility_evaluator_agent",
            "text": report["status_reason"],
            "tool_calls": ["evaluate_trip_feasibility"],
        }
    ]
    if not report["feasible"]:
        msg = (
            f"### Trip Not Currently Feasible\n\n{report['status_reason']}\n\n"
            "Select one of the verified adjustments above to make this trip feasible."
        )
        steps.append({"agent": "infeasible_advisor_agent", "text": msg, "tool_calls": ["find_feasible_alternatives"]})
        return msg, steps

    _ensure_deterministic_verified_plan(state)
    vp = state.get("verified_plan") or {}
    cs = vp.get("cost_summary") or {}
    msg = (
        f"### Trip Feasible & Budget Verified\n\n"
        f"Estimated total cost is **${cs.get('total_estimated_usd', 0):,.2f}** against your "
        f"**${cs.get('budget_usd', req.total_budget_usd):,.2f}** budget "
        f"(**${cs.get('remaining_budget_usd', 0):,.2f}** remaining cushion)."
    )
    steps.append(
        {
            "agent": "budget_audit_loop",
            "text": msg,
            "tool_calls": ["search_flights", "search_hotels", "search_activities", "audit_itinerary_budget"],
        }
    )
    return msg, steps


def _get_or_build_ui_runner(app: FastAPI) -> Runner:
    runner: Runner | None = getattr(app.state, "ui_runner", None)
    if runner is not None:
        return runner
    from voyage_gate.agent import app as adk_app

    runner = Runner(
        app=adk_app,
        session_service=services.get_session_service(),
        artifact_service=services.get_artifact_service(),
        memory_service=_MEMORY_SERVICE,
        auto_create_session=True,
    )
    app.state.ui_runner = runner
    return runner


async def _execute_agent_turn(
    app: FastAPI,
    *,
    user_id: str,
    session_id: str | None,
    prompt_text: str,
    structured_req: TripRequest | None = None,
) -> dict[str, Any]:
    """Run one turn through ADK Runner (or deterministic fallback if unauthenticated) and collect UI state."""
    auth_mode = ensure_genai_env_configured()
    session_service = services.get_session_service()
    app_name = "voyage_gate"

    session = None
    if session_id:
        session = await session_service.get_session(
            app_name=app_name, user_id=user_id, session_id=session_id
        )
    if session is None:
        session = await session_service.create_session(
            app_name=app_name, user_id=user_id, session_id=session_id
        )

    # Clear per-turn transient outputs while preserving user:* preferences & conversation history
    turn_reset_keys: dict[str, Any] = {
        "guardrail_blocked": None,
        "trace_events": [],
    }
    if structured_req is not None:
        turn_reset_keys.update(
            {
                "trip_request": structured_req.model_dump(mode="json"),
                "feasibility_report": None,
                "verified_plan": None,
                "draft_plan": None,
                "budget_audit": None,
                "plan_markdown": None,
            }
        )
    await session_service.append_event(
        session,
        Event(author="system", actions=EventActions(state_delta=turn_reset_keys)),
    )

    token = current_session_id.set(session.id)
    tracer = get_tracer("voyage_gate.http")
    agent_steps: list[dict[str, Any]] = []
    final_text = ""
    execution_mode = "adk_multi_agent" if auth_mode != "offline_fallback" else "deterministic_fallback"

    try:
        with tracer.start_as_current_span("http.voyage_gate_turn") as root_span:
            root_span.set_attribute("voyage_gate.session_id", session.id)
            root_span.set_attribute("voyage_gate.auth_mode", auth_mode)

            if auth_mode == "offline_fallback" and structured_req is not None:
                fallback_delta: dict[str, Any] = dict(session.state)
                final_text, agent_steps = _run_offline_deterministic_fallback(
                    structured_req, fallback_delta
                )
                await session_service.append_event(
                    session,
                    Event(author="system", actions=EventActions(state_delta=fallback_delta)),
                )
            elif auth_mode == "offline_fallback":
                raise HTTPException(
                    status_code=503,
                    detail="Conversational chat requires Gemini or Vertex AI credentials. Structured form evaluation still works offline.",
                )
            else:
                runner = _get_or_build_ui_runner(app)
                step_map: dict[str, dict[str, Any]] = {}
                async for event in runner.run_async(
                    user_id=user_id,
                    session_id=session.id,
                    new_message=types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=prompt_text)],
                    ),
                ):
                    author = event.author or "agent"
                    if author == "user":
                        continue
                    entry = step_map.setdefault(
                        author, {"agent": author, "text": "", "tool_calls": []}
                    )
                    if event.content and event.content.parts:
                        for part in event.content.parts:
                            fc = getattr(part, "function_call", None)
                            if fc and fc.name and fc.name not in entry["tool_calls"]:
                                entry["tool_calls"].append(fc.name)
                            if getattr(part, "text", None) and not getattr(event, "partial", False):
                                entry["text"] = part.text
                                final_text = part.text

                agent_steps = list(step_map.values())

        refreshed = await session_service.get_session(
            app_name=app_name, user_id=user_id, session_id=session.id
        )
        final_state = dict(refreshed.state) if refreshed is not None else dict(session.state)

        # Ensure deterministic consistency if structured_req was submitted and LLM skipped tool call
        if structured_req is not None and not final_state.get("guardrail_blocked"):
            patched = False
            if not final_state.get("feasibility_report"):
                _run_offline_deterministic_fallback(structured_req, final_state)
                patched = True
            elif final_state["feasibility_report"].get("feasible") and not final_state.get("verified_plan"):
                _ensure_deterministic_verified_plan(final_state)
                patched = True
            if patched and refreshed is not None:
                await session_service.append_event(
                    refreshed,
                    Event(author="system", actions=EventActions(state_delta=final_state)),
                )

        if refreshed is not None:
            try:
                await _MEMORY_SERVICE.add_session_to_memory(refreshed)
            except Exception:
                pass

        spans = get_span_exporter().get_spans(session_id=session.id, limit=60)
        return {
            "session_id": session.id,
            "execution_mode": execution_mode,
            "auth_mode": auth_mode,
            "assistant_message": final_text,
            "guardrail_blocked": final_state.get("guardrail_blocked"),
            "agent_steps": agent_steps,
            "trip_request": final_state.get("trip_request"),
            "feasibility_report": final_state.get("feasibility_report"),
            "verified_plan": final_state.get("verified_plan"),
            "plan_markdown": final_state.get("plan_markdown"),
            "user_preferences": {
                "home_origin": final_state.get("user:home_origin"),
                "preferred_tier": final_state.get("user:preferred_tier"),
                "interests": final_state.get("user:interests", []),
                "past_destinations": final_state.get("user:past_destinations", []),
            },
            "trace_spans": spans,
        }
    finally:
        current_session_id.reset(token)


def attach_voyage_gate_ui_routes(app: FastAPI) -> None:
    """Attach VoyageGate REST API and single-page Web UI onto the FastAPI app."""
    # Remove default ADK `/` -> `/dev-ui` redirect so `/` serves the Travel Planner UI
    app.router.routes = [
        r for r in app.router.routes if getattr(r, "path", None) != "/"
    ]

    if STATIC_DIR.exists() and not any(
        getattr(r, "path", None) == "/static" for r in app.router.routes
    ):
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="voyage_static")

    router = APIRouter()

    @router.get("/", include_in_schema=False)
    @router.get("/ui", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @router.get("/api/status")
    async def api_status() -> dict[str, Any]:
        settings = get_settings()
        auth_mode = ensure_genai_env_configured()
        seen_hubs: dict[str, str] = {}
        for hub in ORIGIN_HUBS.values():
            seen_hubs[hub.code] = f"{hub.city} ({hub.code})"
        return {
            "app": settings.app_name,
            "model": settings.model_name,
            "auth_mode": auth_mode,
            "live_llm_ready": auth_mode != "offline_fallback",
            "origins": [{"code": k, "label": v} for k, v in sorted(seen_hubs.items())],
            "destinations": [
                {"city": d.city, "country": d.country, "code": d.airport_code}
                for d in sorted(list_curated_destinations(), key=lambda x: x.city)
            ],
        }

    @router.post("/api/plan")
    async def api_plan(payload: PlanFormPayload) -> dict[str, Any]:
        try:
            trip_req = TripRequest(
                origin=payload.origin,
                destination=payload.destination,
                start_date=payload.start_date,  # type: ignore[arg-type]
                end_date=payload.end_date,  # type: ignore[arg-type]
                travelers=payload.travelers,
                total_budget_usd=payload.total_budget_usd,
                comfort_tier=payload.comfort_tier,
                interests=payload.interests,
                notes=payload.notes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        prompt = _format_form_as_prompt(payload)
        return await _execute_agent_turn(
            app,
            user_id=payload.user_id,
            session_id=payload.session_id,
            prompt_text=prompt,
            structured_req=trip_req,
        )

    @router.post("/api/chat")
    async def api_chat(payload: ChatTurnPayload) -> dict[str, Any]:
        return await _execute_agent_turn(
            app,
            user_id=payload.user_id,
            session_id=payload.session_id,
            prompt_text=payload.message,
            structured_req=None,
        )

    @router.get("/api/traces")
    async def api_traces(
        session_id: str | None = Query(default=None),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> dict[str, Any]:
        spans = get_span_exporter().get_spans(session_id=session_id, limit=limit)
        return {"spans": spans, "count": len(spans)}

    @router.get("/api/sessions/{session_id}/markdown", response_class=PlainTextResponse)
    async def download_markdown(
        session_id: str,
        user_id: str = Query(default="web-traveler"),
    ) -> PlainTextResponse:
        sess = await services.get_session_service().get_session(
            app_name="voyage_gate", user_id=user_id, session_id=session_id
        )
        if sess is None or not sess.state.get("plan_markdown"):
            raise HTTPException(status_code=404, detail="No verified itinerary markdown found for session.")
        vp = sess.state.get("verified_plan") or {}
        fname = vp.get("artifact_filename") or "voyage_gate_itinerary.md"
        return PlainTextResponse(
            content=str(sess.state["plan_markdown"]),
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    app.include_router(router)


# Re-export unified FastAPI app so `uvicorn voyage_gate.server:app` and `voyage_gate.fast_api_app:app` are identical
from voyage_gate.fast_api_app import app as app  # noqa: E402

"""Standalone Cloud Run FastAPI Web UI Gateway for VoyageGate (Tier 2).

Zero Python imports from `voyage_gate` — communicates strictly over HTTP/HTTPS
with Tier 1 (`AGENT_RUNTIME_ID` on Vertex AI Agent Runtime or `LOCAL_AGENT_URL`).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Literal

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from frontend.runtime_client import AgentRuntimeClient

load_dotenv()

STATIC_DIR = Path(__file__).resolve().parent / "static"

ComfortTier = Literal["budget", "standard", "luxury"]

# Static UI autocomplete hints (purely cosmetic suggestions; free-text cities work too)
SUGGESTED_ORIGINS = [
    {"code": "BOS", "label": "Boston (BOS)"},
    {"code": "CDG", "label": "Paris (CDG)"},
    {"code": "DFW", "label": "Dallas (DFW)"},
    {"code": "JFK", "label": "New York (JFK)"},
    {"code": "LAX", "label": "Los Angeles (LAX)"},
    {"code": "LHR", "label": "London (LHR)"},
    {"code": "MIA", "label": "Miami (MIA)"},
    {"code": "NRT", "label": "Tokyo (NRT)"},
    {"code": "ORD", "label": "Chicago (ORD)"},
    {"code": "SAN", "label": "San Diego (SAN)"},
    {"code": "SEA", "label": "Seattle (SEA)"},
    {"code": "SFO", "label": "San Francisco (SFO)"},
]

SUGGESTED_DESTINATIONS = [
    {"city": "Bali", "country": "Indonesia", "code": "DPS"},
    {"city": "Banff", "country": "Canada", "code": "YYC"},
    {"city": "Bangkok", "country": "Thailand", "code": "BKK"},
    {"city": "Cancun", "country": "Mexico", "code": "CUN"},
    {"city": "Honolulu", "country": "United States", "code": "HNL"},
    {"city": "Lisbon", "country": "Portugal", "code": "LIS"},
    {"city": "London", "country": "United Kingdom", "code": "LHR"},
    {"city": "Mexico City", "country": "Mexico", "code": "MEX"},
    {"city": "New York", "country": "United States", "code": "JFK"},
    {"city": "Paris", "country": "France", "code": "CDG"},
    {"city": "Reykjavik", "country": "Iceland", "code": "KEF"},
    {"city": "Rome", "country": "Italy", "code": "FCO"},
    {"city": "San Diego", "country": "United States", "code": "SAN"},
    {"city": "San Francisco", "country": "United States", "code": "SFO"},
    {"city": "Sydney", "country": "Australia", "code": "SYD"},
    {"city": "Tokyo", "country": "Japan", "code": "NRT"},
]


class PlanFormPayload(BaseModel):
    """Validated trip form input submitted from the browser UI."""

    session_id: str | None = None
    user_id: str = Field(default="web-traveler", min_length=1)
    origin: str = Field(..., min_length=2)
    destination: str = Field(..., min_length=2)
    start_date: date
    end_date: date
    travelers: int = Field(default=2, ge=1, le=20)
    total_budget_usd: float = Field(..., gt=0)
    comfort_tier: ComfortTier = "standard"
    interests: list[str] = Field(default_factory=lambda: ["culture", "food"])
    notes: str | None = None

    @model_validator(mode="after")
    def validate_date_order(self) -> PlanFormPayload:
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be strictly after start_date")
        return self


class ChatTurnPayload(BaseModel):
    """Validated follow-up chat input submitted from the browser UI."""

    session_id: str | None = None
    user_id: str = Field(default="web-traveler", min_length=1)
    message: str = Field(..., min_length=1)


def _format_form_as_prompt(payload: PlanFormPayload) -> str:
    interests_str = ", ".join(payload.interests) if payload.interests else "general sightseeing"
    prompt = (
        f"Evaluate trip feasibility and build a budget-verified plan if feasible:\n"
        f"- Origin: {payload.origin}\n"
        f"- Destination: {payload.destination}\n"
        f"- Dates: {payload.start_date.isoformat()} to {payload.end_date.isoformat()}\n"
        f"- Travelers: {payload.travelers}\n"
        f"- Total Group Budget: ${payload.total_budget_usd:,.2f} USD\n"
        f"- Preferred Comfort Tier: {payload.comfort_tier}\n"
        f"- Interests: {interests_str}"
    )
    if payload.notes and payload.notes.strip():
        prompt += f"\n- Additional Notes: {payload.notes.strip()}"
    return prompt


def create_frontend_app(runtime_client: AgentRuntimeClient | None = None) -> FastAPI:
    """Create the standalone Tier 2 Frontend FastAPI app."""
    app = FastAPI(
        title="VoyageGate Web Dashboard",
        description="Decoupled Cloud Run frontend tier for VoyageGate ADK Agent Runtime.",
        version="0.1.0",
    )
    app.state.runtime_client = runtime_client or AgentRuntimeClient()

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="frontend_static")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "tier": "frontend"}

    @app.get("/", include_in_schema=False)
    @app.get("/ui", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/status")
    async def api_status() -> dict[str, Any]:
        client: AgentRuntimeClient = app.state.runtime_client
        reachable, cfg = await client.check_backend_reachable()
        return {
            "app": cfg.app_name,
            "tier": "frontend",
            "backend_mode": cfg.mode,
            "backend_target": cfg.display_target,
            "backend_reachable": reachable,
            "origins": SUGGESTED_ORIGINS,
            "destinations": SUGGESTED_DESTINATIONS,
        }

    @app.post("/api/plan")
    async def api_plan(payload: PlanFormPayload) -> dict[str, Any]:
        client: AgentRuntimeClient = app.state.runtime_client
        prompt = _format_form_as_prompt(payload)
        try:
            return await client.run_turn(
                user_id=payload.user_id,
                session_id=payload.session_id,
                prompt_text=prompt,
                reset_trip_outputs=True,
            )
        except httpx.ConnectError as exc:
            raise HTTPException(
                status_code=502,
                detail="Cannot reach VoyageGate Agent Backend. Start the backend server (`make run-backend`) or configure `AGENT_RUNTIME_ID`.",
            ) from exc
        except (httpx.HTTPStatusError, RuntimeError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/chat")
    async def api_chat(payload: ChatTurnPayload) -> dict[str, Any]:
        client: AgentRuntimeClient = app.state.runtime_client
        try:
            return await client.run_turn(
                user_id=payload.user_id,
                session_id=payload.session_id,
                prompt_text=payload.message,
                reset_trip_outputs=False,
            )
        except httpx.ConnectError as exc:
            raise HTTPException(
                status_code=502,
                detail="Cannot reach VoyageGate Agent Backend. Start the backend server (`make run-backend`) or configure `AGENT_RUNTIME_ID`.",
            ) from exc
        except (httpx.HTTPStatusError, RuntimeError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/traces")
    async def api_traces(
        session_id: str | None = Query(default=None),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> dict[str, Any]:
        client: AgentRuntimeClient = app.state.runtime_client
        spans = client.get_traces(session_id=session_id, limit=limit)
        return {"spans": spans, "count": len(spans)}

    @app.get("/api/sessions/{session_id}/markdown", response_class=PlainTextResponse)
    async def download_markdown(session_id: str) -> PlainTextResponse:
        client: AgentRuntimeClient = app.state.runtime_client
        md, fname = client.get_session_markdown(session_id)
        if not md:
            raise HTTPException(status_code=404, detail="No verified itinerary markdown found for session.")
        return PlainTextResponse(
            content=md,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    return app


app = create_frontend_app()

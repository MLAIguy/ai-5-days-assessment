"""Tests for Tier 2 decoupled frontend gateway (`frontend/`) and wire protocols."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from frontend.main import create_frontend_app
from frontend.runtime_client import AgentRuntimeClient

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIR = REPO_ROOT / "frontend"


def test_strict_architectural_decoupling_zero_backend_imports() -> None:
    """Guarantee `frontend/` never imports anything from `voyage_gate`."""
    py_files = list(FRONTEND_DIR.rglob("*.py"))
    assert len(py_files) >= 3

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("voyage_gate"), (
                        f"Coupling violation in {py_file}: imports {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("voyage_gate"), (
                    f"Coupling violation in {py_file}: imports from {node.module}"
                )


async def test_frontend_ui_and_static_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENT_RUNTIME_ID", raising=False)
    monkeypatch.setenv("LOCAL_AGENT_URL", "http://local-adk:8000")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404)

    rt_client = AgentRuntimeClient(transport=httpx.MockTransport(handler))
    ui_app = create_frontend_app(runtime_client=rt_client)

    async with AsyncClient(transport=ASGITransport(app=ui_app), base_url="http://ui") as client:
        index_res = await client.get("/")
        assert index_res.status_code == 200
        assert "VoyageGate" in index_res.text

        js_res = await client.get("/static/app.js")
        assert js_res.status_code == 200

        health_res = await client.get("/health")
        assert health_res.status_code == 200
        assert health_res.json()["tier"] == "frontend"

        status_res = await client.get("/api/status")
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["backend_reachable"] is True
        assert body["backend_mode"] == "adk_http"


async def test_frontend_vertex_agent_runtime_stream_query_protocol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Tier 2 frontend speaks Vertex AI Agent Runtime `:query` and `:streamQuery` NDJSON."""
    monkeypatch.setenv(
        "AGENT_RUNTIME_ID",
        "projects/synthetic-proj/locations/us-central1/reasoningEngines/987654321",
    )
    monkeypatch.setenv("AGENT_BEARER_TOKEN", "synthetic-iam-token")

    captured_requests: list[httpx.Request] = []

    def mock_vertex_runtime(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        assert request.headers.get("Authorization") == "Bearer synthetic-iam-token"

        if request.url.path.endswith(":query"):
            body = json.loads(request.content.decode("utf-8"))
            assert body["class_method"] == "async_create_session"
            return httpx.Response(200, json={"output": {"id": "vertex-sess-42"}})

        if request.url.path.endswith(":streamQuery"):
            events: list[dict[str, Any]] = [
                {
                    "id": "ev-1",
                    "author": "feasibility_evaluator_agent",
                    "content": {
                        "parts": [
                            {
                                "function_call": {
                                    "name": "evaluate_trip_feasibility",
                                    "args": {"destination": "Lisbon"},
                                }
                            }
                        ]
                    },
                    "actions": {
                        "state_delta": {
                            "user:home_origin": "SFO",
                            "trip_request": {
                                "origin": "SFO",
                                "destination": "Lisbon",
                                "start_date": "2027-05-10",
                                "end_date": "2027-05-16",
                                "travelers": 2,
                                "total_budget_usd": 4500.0,
                                "comfort_tier": "standard",
                            },
                            "feasibility_report": {
                                "feasible": True,
                                "status_reason": "Feasible within $4,500 cap.",
                                "headroom_usd": 1200.0,
                                "shortfall_usd": 0.0,
                                "transit_hours_one_way": 13.5,
                                "recommended_min_nights": 4,
                                "season_label": "shoulder",
                                "floor_breakdown": {
                                    "min_flights_usd": 1600.0,
                                    "min_hotel_usd": 900.0,
                                    "rooms_required": 1,
                                    "min_meals_transit_usd": 500.0,
                                    "total_floor_usd": 3000.0,
                                },
                                "warnings": [],
                                "alternatives": [],
                            },
                        }
                    },
                },
                {
                    "id": "ev-2",
                    "author": "budget_auditor_agent",
                    "content": {"parts": [{"function_call": {"name": "approve_itinerary", "args": {}}}]},
                    "actions": {
                        "state_delta": {
                            "verified_plan": {
                                "artifact_filename": "itinerary_lisbon.md",
                                "cost_summary": {
                                    "flights_usd": 1700.0,
                                    "hotel_usd": 1197.0,
                                    "meals_and_transit_usd": 900.0,
                                    "activities_usd": 180.0,
                                    "total_estimated_usd": 3977.0,
                                    "budget_usd": 4500.0,
                                    "remaining_budget_usd": 523.0,
                                },
                                "selected_flight": {
                                    "airline": "Horizon Connect Air",
                                    "cabin": "economy",
                                    "stops": 0,
                                    "duration_hours_one_way": 13.5,
                                    "price_per_person_usd": 850.0,
                                    "notes": "Direct",
                                },
                                "selected_hotel": {
                                    "name": "Baixa Boutique",
                                    "stars": 4,
                                    "rooms_required": 1,
                                    "neighborhood": "Baixa",
                                    "nightly_rate_per_room_usd": 175.0,
                                    "tax_rate_pct": 14.0,
                                    "amenities": ["Breakfast"],
                                },
                                "days": [
                                    {
                                        "day_number": 1,
                                        "date_str": "2027-05-10",
                                        "theme": "Alfama Arrival",
                                        "activities": [],
                                        "meals_and_transit_usd": 150.0,
                                        "day_total_usd": 150.0,
                                    }
                                ],
                            },
                            "plan_markdown": "# Lisbon Verified Plan\n\nTotal: $3,977.00",
                        }
                    },
                },
                {
                    "id": "ev-3",
                    "author": "final_presenter_agent",
                    "partial": False,
                    "content": {"parts": [{"text": "Your Lisbon plan is verified under $4,500!"}]},
                },
            ]
            ndjson = "\n".join(json.dumps(e) for e in events) + "\n"
            return httpx.Response(200, content=ndjson.encode("utf-8"))

        return httpx.Response(404)

    rt_client = AgentRuntimeClient(transport=httpx.MockTransport(mock_vertex_runtime))
    ui_app = create_frontend_app(runtime_client=rt_client)

    async with AsyncClient(transport=ASGITransport(app=ui_app), base_url="http://ui") as client:
        plan_res = await client.post(
            "/api/plan",
            json={
                "origin": "SFO",
                "destination": "Lisbon",
                "start_date": "2027-05-10",
                "end_date": "2027-05-16",
                "travelers": 2,
                "total_budget_usd": 4500,
                "comfort_tier": "standard",
            },
        )
        assert plan_res.status_code == 200
        payload = plan_res.json()
        assert payload["session_id"] == "vertex-sess-42"
        assert payload["execution_mode"] == "agent_runtime"
        assert payload["feasibility_report"]["feasible"] is True
        assert payload["verified_plan"]["cost_summary"]["total_estimated_usd"] == 3977.0
        assert payload["user_preferences"]["home_origin"] == "SFO"

        md_res = await client.get("/api/sessions/vertex-sess-42/markdown")
        assert md_res.status_code == 200
        assert "Lisbon Verified Plan" in md_res.text

        traces_res = await client.get("/api/traces", params={"session_id": "vertex-sess-42"})
        assert traces_res.status_code == 200
        assert traces_res.json()["count"] >= 2

    assert len(captured_requests) == 2


async def test_frontend_local_adk_sse_protocol_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Tier 2 frontend speaks ADK `/run_sse` camelCase SSE events and validates dates."""
    monkeypatch.delenv("AGENT_RUNTIME_ID", raising=False)
    monkeypatch.setenv("LOCAL_AGENT_URL", "http://local-adk:8000")

    def mock_adk_sse(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sessions"):
            return httpx.Response(200, json={"id": "local-sess-9"})
        if request.url.path == "/run_sse":
            sse_event = {
                "id": "sse-1",
                "author": "infeasible_advisor_agent",
                "partial": False,
                "content": {
                    "parts": [
                        {"functionCall": {"name": "find_feasible_alternatives", "args": {}}},
                        {"text": "Trip exceeds $2,200 budget; consider alternatives."},
                    ]
                },
                "actions": {
                    "stateDelta": {
                        "feasibility_report": {
                            "feasible": False,
                            "status_reason": "Floor $7,825 exceeds $2,200 budget.",
                            "shortfall_usd": 5625.0,
                            "headroom_usd": 0.0,
                            "transit_hours_one_way": 14.1,
                            "recommended_min_nights": 4,
                            "season_label": "peak",
                            "floor_breakdown": {
                                "min_flights_usd": 3692.0,
                                "min_hotel_usd": 2593.0,
                                "rooms_required": 2,
                                "min_meals_transit_usd": 1540.0,
                                "total_floor_usd": 7825.0,
                            },
                            "alternatives": [
                                {
                                    "label": "Raise budget to $11,940",
                                    "action_type": "increase_budget",
                                    "summary": "Covers 4 travelers",
                                    "estimated_total_usd": 11940.0,
                                    "patch": {"total_budget_usd": 11940.0},
                                }
                            ],
                        }
                    }
                },
            }
            sse_body = f"data: {json.dumps(sse_event)}\n\n"
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=sse_body.encode("utf-8"),
            )
        return httpx.Response(404)

    rt_client = AgentRuntimeClient(transport=httpx.MockTransport(mock_adk_sse))
    ui_app = create_frontend_app(runtime_client=rt_client)

    async with AsyncClient(transport=ASGITransport(app=ui_app), base_url="http://ui") as client:
        # Invalid date order -> 422
        bad_res = await client.post(
            "/api/plan",
            json={
                "origin": "LAX",
                "destination": "Paris",
                "start_date": "2027-07-17",
                "end_date": "2027-07-10",
                "travelers": 4,
                "total_budget_usd": 2200,
            },
        )
        assert bad_res.status_code == 422

        # Infeasible trip via ADK SSE
        res = await client.post(
            "/api/plan",
            json={
                "origin": "LAX",
                "destination": "Paris",
                "start_date": "2027-07-10",
                "end_date": "2027-07-17",
                "travelers": 4,
                "total_budget_usd": 2200,
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["session_id"] == "local-sess-9"
        assert data["feasibility_report"]["feasible"] is False
        assert data["verified_plan"] is None
        assert len(data["feasibility_report"]["alternatives"]) == 1

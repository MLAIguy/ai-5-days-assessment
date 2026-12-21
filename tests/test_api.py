"""Phase 4 FastAPI backend and Web UI smoke & functional tests."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from voyage_gate.server import app


@pytest.fixture
def force_offline_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force deterministic offline mode during unit/API tests so no network calls occur."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setattr("voyage_gate.config.detect_adc_project", lambda: None)


async def test_web_ui_and_static_assets_served(force_offline_mode: None) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        index_res = await client.get("/")
        assert index_res.status_code == 200
        assert "VoyageGate" in index_res.text

        js_res = await client.get("/static/app.js")
        assert js_res.status_code == 200
        assert "submitPlanForm" in js_res.text

        health_res = await client.get("/health")
        assert health_res.status_code == 200

        status_res = await client.get("/api/status")
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["app"] == "voyage_gate"
        assert len(body["destinations"]) >= 12


async def test_api_plan_feasible_and_markdown_download(force_offline_mode: None) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/plan",
            json={
                "origin": "SFO",
                "destination": "Lisbon",
                "start_date": "2027-05-10",
                "end_date": "2027-05-16",
                "travelers": 2,
                "total_budget_usd": 4500,
                "comfort_tier": "standard",
                "interests": ["culture", "food"],
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["feasibility_report"]["feasible"] is True
        assert data["verified_plan"] is not None
        assert data["verified_plan"]["cost_summary"]["total_estimated_usd"] <= 4500
        session_id = data["session_id"]

        md_res = await client.get(f"/api/sessions/{session_id}/markdown")
        assert md_res.status_code == 200
        assert "Verified Budget Breakdown" in md_res.text

        traces_res = await client.get("/api/traces", params={"session_id": session_id})
        assert traces_res.status_code == 200
        assert traces_res.json()["count"] >= 1


async def test_api_plan_infeasible_returns_alternatives_and_skips_itinerary(
    force_offline_mode: None,
) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/plan",
            json={
                "origin": "LAX",
                "destination": "Paris",
                "start_date": "2027-07-10",
                "end_date": "2027-07-17",
                "travelers": 4,
                "total_budget_usd": 2200,
                "comfort_tier": "standard",
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["feasibility_report"]["feasible"] is False
        assert data["verified_plan"] is None
        assert len(data["feasibility_report"]["alternatives"]) >= 2


async def test_api_plan_rejects_invalid_date_order(force_offline_mode: None) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/plan",
            json={
                "origin": "SFO",
                "destination": "Lisbon",
                "start_date": "2027-05-16",
                "end_date": "2027-05-10",
                "travelers": 2,
                "total_budget_usd": 4500,
            },
        )
        assert res.status_code == 422

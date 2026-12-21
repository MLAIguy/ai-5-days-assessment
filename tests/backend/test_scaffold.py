"""Phase 1 smoke tests for package scaffold, config, schemas, and ADK availability."""

from datetime import date

import pytest
from pydantic import ValidationError

from voyage_gate.config import get_settings
from voyage_gate.schemas import TripRequest


def test_adk_and_fastapi_imports() -> None:
    import fastapi  # noqa: F401
    import google.adk  # noqa: F401
    import opentelemetry.trace  # noqa: F401


def test_trip_request_computes_nights_and_validates_dates() -> None:
    req = TripRequest(
        origin="SFO",
        destination="Lisbon",
        start_date="2027-05-10",
        end_date="2027-05-16",
        travelers=2,
        total_budget_usd=4200,
        comfort_tier="standard",
    )
    assert req.nights == 6
    assert req.start_date == date(2027, 5, 10)

    with pytest.raises(ValidationError):
        TripRequest(
            origin="SFO",
            destination="Lisbon",
            start_date="2027-05-16",
            end_date="2027-05-10",
            travelers=2,
            total_budget_usd=4200,
        )


def test_settings_defaults() -> None:
    settings = get_settings()
    assert settings.app_name == "voyage_gate"
    assert settings.port > 0


async def test_backend_fast_api_app_exposes_adk_and_playground_routes_without_ui() -> None:
    from httpx import ASGITransport, AsyncClient

    from voyage_gate.fast_api_app import app

    route_paths = {getattr(r, "path", "") for r in app.routes}
    assert "/health" in route_paths
    assert "/api/stream_reasoning_engine" in route_paths
    assert "/api/reasoning_engine" in route_paths
    # Verify UI routes (/api/plan, /static) are NOT coupled into Tier 1 backend
    assert "/api/plan" not in route_paths
    assert "/static" not in route_paths

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://backend") as client:
        res = await client.get("/health")
        assert res.status_code == 200

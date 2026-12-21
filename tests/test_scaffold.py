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

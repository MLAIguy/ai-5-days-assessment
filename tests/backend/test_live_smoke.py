"""Pre-deploy live multi-model availability smoke test across all complexity tiers.

Run explicitly before `agents-cli deploy` with:
    pytest -m integration -v
"""

from __future__ import annotations

import pytest
from google import genai

from voyage_gate.config import ensure_genai_env_configured
from voyage_gate.model_router import ModelRouter


@pytest.mark.integration
def test_all_routed_gemini_complexity_tiers_are_available_on_target_endpoint() -> None:
    """Verify every routed Gemini complexity tier responds 200 OK on the target endpoint."""
    auth_mode = ensure_genai_env_configured()
    if auth_mode == "offline_fallback":
        pytest.skip("No Gemini API key or GCP Application Default Credentials configured.")

    router = ModelRouter()
    client = genai.Client()
    seen_models: set[str] = set()
    for tier, model_id in router.configured_tier_models().items():
        if model_id in seen_models:
            continue
        seen_models.add(model_id)
        response = client.models.generate_content(
            model=model_id,
            contents="Reply with the single word OK.",
        )
        assert response.text is not None, f"Tier {tier!r} ({model_id}) returned empty text"
        assert len(response.text.strip()) > 0

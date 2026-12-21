"""Pre-deploy live model availability smoke test.

Run explicitly before `agents-cli deploy` with:
    pytest -m integration -v
"""

from __future__ import annotations

import pytest
from google import genai

from voyage_gate.config import ensure_genai_env_configured, get_settings


@pytest.mark.integration
def test_configured_gemini_model_is_available_on_target_endpoint() -> None:
    """Verify VOYAGE_MODEL responds 200 OK on the exact endpoint used in production."""
    auth_mode = ensure_genai_env_configured()
    if auth_mode == "offline_fallback":
        pytest.skip("No Gemini API key or GCP Application Default Credentials configured.")

    settings = get_settings()
    client = genai.Client()
    response = client.models.generate_content(
        model=settings.model_name,
        contents="Reply with the single word OK.",
    )
    assert response.text is not None
    assert len(response.text.strip()) > 0

"""Environment configuration and tiered model settings for VoyageGate."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    app_name: str = "voyage_gate"
    # Complexity-tiered Gemini models (all verified on Vertex AI global endpoint)
    fast_model: str = os.getenv("VOYAGE_FAST_MODEL", "gemini-3-flash-preview")
    standard_model: str = os.getenv(
        "VOYAGE_STANDARD_MODEL", os.getenv("VOYAGE_MODEL", "gemini-4-hydrogen")
    )
    reasoning_model: str = os.getenv("VOYAGE_REASONING_MODEL", "gemini-3.1-pro-preview")
    model_name: str = os.getenv("VOYAGE_MODEL", "gemini-4-hydrogen")
    port: int = int(os.getenv("PORT", "8080"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    otel_service_name: str = os.getenv("OTEL_SERVICE_NAME", "voyage-gate-agent")
    otel_exporter_endpoint: str | None = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or None
    use_vertex_ai: bool = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE").upper() in {
        "TRUE",
        "1",
        "YES",
    }
    google_cloud_project: str | None = os.getenv("GOOGLE_CLOUD_PROJECT") or None
    google_cloud_location: str = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")

    def has_llm_credentials(self) -> bool:
        """Return True if Gemini API key, Vertex AI env, or local GCP ADC is available."""
        for key_var in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
            api_key = os.getenv(key_var, "").strip()
            if api_key and api_key not in ("your-gemini-api-key-here", "your-api-key-here"):
                return True
        if self.use_vertex_ai and self.google_cloud_project:
            return True
        return detect_adc_project() is not None


def detect_adc_project() -> str | None:
    """Return project_id if Google Application Default Credentials are configured locally."""
    if env_proj := os.getenv("GOOGLE_CLOUD_PROJECT", "").strip():
        if env_proj != "your-gcp-project-id":
            return env_proj
    try:
        import configparser

        import google.auth

        creds, project_id = google.auth.default()
        if project_id:
            return project_id
        if creds is not None:
            gcloud_dir = Path.home() / ".config" / "gcloud"
            active_name = "default"
            active_file = gcloud_dir / "active_config"
            if active_file.is_file():
                active_name = active_file.read_text(encoding="utf-8").strip() or "default"
            cfg_file = gcloud_dir / "configurations" / f"config_{active_name}"
            if cfg_file.is_file():
                parser = configparser.ConfigParser()
                parser.read(cfg_file, encoding="utf-8")
                return parser.get("core", "project", fallback=None)
        return None
    except Exception:
        return None


def ensure_genai_env_configured() -> str:
    """Auto-configure Vertex AI env vars if ADC is present and no API key is set."""
    for key_var in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        val = os.getenv(key_var, "").strip()
        if val and val not in ("your-gemini-api-key-here", "your-api-key-here"):
            return "api_key"

    project_id = detect_adc_project()
    if project_id:
        os.environ.setdefault("GOOGLE_CLOUD_PROJECT", project_id)
        os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "true")
        return "vertex_ai"

    return "offline_fallback"


def get_settings() -> Settings:
    """Load current runtime settings."""
    std = os.getenv("VOYAGE_STANDARD_MODEL", os.getenv("VOYAGE_MODEL", "gemini-4-hydrogen"))
    return Settings(
        fast_model=os.getenv("VOYAGE_FAST_MODEL", "gemini-3-flash-preview"),
        standard_model=std,
        reasoning_model=os.getenv("VOYAGE_REASONING_MODEL", "gemini-3.1-pro-preview"),
        model_name=std,
        port=int(os.getenv("PORT", "8080")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        otel_service_name=os.getenv("OTEL_SERVICE_NAME", "voyage-gate-agent"),
        otel_exporter_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or None,
        use_vertex_ai=os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE").upper()
        in {"TRUE", "1", "YES"},
        google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
        google_cloud_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
    )

"""Strategic task-complexity model routing with resilient multi-model fallback."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Literal

from google.adk.models import Gemini
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from google.genai.errors import APIError

from voyage_gate.config import Settings, get_settings
from voyage_gate.observability import log_structured

TaskComplexity = Literal["low", "medium", "high"]


class ResilientGemini(Gemini):
    """ADK Gemini wrapper that automatically degrades to verified fallback models on 404/429/503."""

    complexity_tier: TaskComplexity = "medium"
    fallback_models: tuple[str, ...] = ()

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        try:
            async for resp in super().generate_content_async(llm_request, stream=stream):
                yield resp
            return
        except APIError as primary_err:
            status_code = getattr(primary_err, "code", None)
            if status_code not in (404, 429, 503) or not self.fallback_models:
                raise

            last_err: Exception = primary_err
            for fb_name in self.fallback_models:
                if fb_name == self.model:
                    continue
                log_structured(
                    "model_fallback_activated",
                    complexity_tier=self.complexity_tier,
                    primary_model=self.model,
                    fallback_model=fb_name,
                    reason_code=status_code,
                )
                fb_llm = Gemini(model=fb_name, retry_options=self.retry_options)
                fb_request = llm_request.model_copy(update={"model": fb_name})
                try:
                    async for resp in fb_llm.generate_content_async(fb_request, stream=stream):
                        yield resp
                    return
                except APIError as fb_err:
                    last_err = fb_err
                    continue
            raise last_err


class ModelRouter:
    """Routes sub-agents to cost- and latency-appropriate Gemini tiers based on task complexity.

    - `low`: High-throughput extraction & parallel catalog scouting (`fast_model`)
    - `medium`: Deterministic tool verification & structured presentation (`standard_model`)
    - `high`: Multi-constraint budget trade-off synthesis & infeasible recovery (`reasoning_model`)
    """

    def __init__(
        self,
        settings: Settings | None = None,
        override_model: str | BaseLlm | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._override = override_model
        self._retry = types.HttpRetryOptions(attempts=3)

    def for_complexity(self, complexity: TaskComplexity) -> str | BaseLlm:
        """Return the configured model instance for `complexity` (`low`, `medium`, or `high`)."""
        if self._override is not None:
            return self._override

        s = self._settings
        if complexity == "low":
            return ResilientGemini(
                model=s.fast_model,
                complexity_tier="low",
                fallback_models=(s.standard_model,),
                retry_options=self._retry,
            )
        if complexity == "high":
            return ResilientGemini(
                model=s.reasoning_model,
                complexity_tier="high",
                fallback_models=("gemini-4-carbon", s.standard_model, s.fast_model),
                retry_options=self._retry,
            )
        return ResilientGemini(
            model=s.standard_model,
            complexity_tier="medium",
            fallback_models=(s.fast_model,),
            retry_options=self._retry,
        )

    def configured_tier_models(self) -> dict[TaskComplexity, str]:
        """Return mapping of complexity tier -> primary model ID for diagnostics & smoke tests."""
        return {
            "low": self._settings.fast_model,
            "medium": self._settings.standard_model,
            "high": self._settings.reasoning_model,
        }

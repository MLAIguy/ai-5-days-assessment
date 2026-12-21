"""Decoupled HTTP/SSE & NDJSON client for Vertex AI Agent Runtime and ADK API Server.

Supports two remote transport modes without importing any backend agent code:
1. `agent_runtime` mode (`AGENT_RUNTIME_ID` set): invokes Vertex AI Agent Runtime
   `:query` (`async_create_session`) and `:streamQuery` (`async_stream_query`)
   authenticated via Google Cloud IAM / ADC (`roles/aiplatform.user`).
2. `adk_http` mode (`LOCAL_AGENT_URL`, default `http://127.0.0.1:8000`): invokes
   an ADK FastAPI server's `/apps/{app_name}/users/{user_id}/sessions` and `/run_sse`.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

_RESOURCE_RE = re.compile(
    r"^projects/(?P<project>[^/]+)/locations/(?P<location>[^/]+)/reasoningEngines/(?P<engine_id>[^/:]+)$"
)


@dataclass(frozen=True)
class RuntimeTargetConfig:
    """Resolved network target for the Tier 1 Agent Backend."""

    mode: str  # "agent_runtime" | "adk_http"
    base_url: str
    app_name: str
    display_target: str


def resolve_runtime_target() -> RuntimeTargetConfig:
    """Resolve Tier 1 backend endpoint from environment variables."""
    app_name = os.getenv("AGENT_APP_NAME", "voyage_gate").strip() or "voyage_gate"
    runtime_id = os.getenv("AGENT_RUNTIME_ID", "").strip()

    if runtime_id:
        if runtime_id.startswith("https://"):
            cleaned = runtime_id.rstrip("/")
            for suffix in (":streamQuery", ":query"):
                if cleaned.endswith(suffix):
                    cleaned = cleaned[: -len(suffix)]
            return RuntimeTargetConfig(
                mode="agent_runtime",
                base_url=cleaned,
                app_name=app_name,
                display_target="Vertex AI Agent Runtime",
            )

        match = _RESOURCE_RE.match(runtime_id)
        if match:
            loc = match.group("location")
            url = f"https://{loc}-aiplatform.googleapis.com/v1/{runtime_id}"
            return RuntimeTargetConfig(
                mode="agent_runtime",
                base_url=url,
                app_name=app_name,
                display_target=f"Agent Runtime ({loc})",
            )

        project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        region = os.getenv("GOOGLE_CLOUD_REGION", "us-central1").strip() or "us-central1"
        if project:
            res_path = f"projects/{project}/locations/{region}/reasoningEngines/{runtime_id}"
            url = f"https://{region}-aiplatform.googleapis.com/v1/{res_path}"
            return RuntimeTargetConfig(
                mode="agent_runtime",
                base_url=url,
                app_name=app_name,
                display_target=f"Agent Runtime ({region})",
            )

    local_url = os.getenv("LOCAL_AGENT_URL", "http://127.0.0.1:8000").strip().rstrip("/")
    return RuntimeTargetConfig(
        mode="adk_http",
        base_url=local_url,
        app_name=app_name,
        display_target=f"ADK Backend ({local_url})",
    )


def _get_gcp_bearer_headers() -> dict[str, str]:
    """Obtain an IAM OAuth2 bearer token via Google Application Default Credentials."""
    if explicit_token := os.getenv("AGENT_BEARER_TOKEN", "").strip():
        return {"Authorization": f"Bearer {explicit_token}"}

    import google.auth
    from google.auth.transport.requests import Request as GoogleAuthRequest

    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    credentials.refresh(GoogleAuthRequest())
    return {"Authorization": f"Bearer {credentials.token}"}


class AgentRuntimeClient:
    """Stateless HTTP client + bounded session-projection cache for the Web UI."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        max_cached_sessions: int = 200,
    ) -> None:
        self._transport = transport
        self._max_cached = max_cached_sessions
        self._session_states: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._session_traces: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()

    def _get_cached_state(self, session_id: str) -> dict[str, Any]:
        if session_id not in self._session_states:
            self._session_states[session_id] = {}
            while len(self._session_states) > self._max_cached:
                self._session_states.popitem(last=False)
        return self._session_states[session_id]

    def get_session_markdown(self, session_id: str) -> tuple[str | None, str]:
        state = self._session_states.get(session_id) or {}
        md = state.get("plan_markdown")
        vp = state.get("verified_plan") or {}
        filename = vp.get("artifact_filename") or "voyage_gate_itinerary.md"
        return md, filename

    def get_traces(self, session_id: str | None = None, limit: int = 60) -> list[dict[str, Any]]:
        if session_id:
            return list(self._session_traces.get(session_id, []))[-limit:]
        merged: list[dict[str, Any]] = []
        for items in self._session_traces.values():
            merged.extend(items)
        return merged[-limit:]

    async def check_backend_reachable(self) -> tuple[bool, RuntimeTargetConfig]:
        cfg = resolve_runtime_target()
        if cfg.mode == "agent_runtime":
            # Configured against managed Vertex AI Agent Runtime
            return True, cfg
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=3.0) as client:
                resp = await client.get(f"{cfg.base_url}/health")
                return resp.status_code == 200, cfg
        except httpx.HTTPError:
            return False, cfg

    async def _ensure_session(
        self,
        client: httpx.AsyncClient,
        cfg: RuntimeTargetConfig,
        headers: dict[str, str],
        user_id: str,
        session_id: str | None,
    ) -> str:
        if session_id:
            return session_id

        if cfg.mode == "agent_runtime":
            resp = await client.post(
                f"{cfg.base_url}:query",
                headers=headers,
                json={
                    "class_method": "async_create_session",
                    "input": {"user_id": user_id},
                },
            )
            resp.raise_for_status()
            created_id = (resp.json().get("output") or {}).get("id")
            if not created_id:
                raise RuntimeError("Vertex AI Agent Runtime returned session without an id.")
            return str(created_id)

        resp = await client.post(
            f"{cfg.base_url}/apps/{cfg.app_name}/users/{user_id}/sessions",
            headers=headers,
            json={},
        )
        resp.raise_for_status()
        data = resp.json()
        created_id = data.get("id")
        if not created_id:
            raise RuntimeError("ADK backend returned session without an id.")
        return str(created_id)

    async def _stream_events(
        self,
        client: httpx.AsyncClient,
        cfg: RuntimeTargetConfig,
        headers: dict[str, str],
        *,
        user_id: str,
        session_id: str,
        prompt_text: str,
    ) -> AsyncIterator[dict[str, Any]]:
        if cfg.mode == "agent_runtime":
            payload = {
                "class_method": "async_stream_query",
                "input": {
                    "user_id": user_id,
                    "session_id": session_id,
                    "message": prompt_text,
                },
            }
            async with client.stream(
                "POST",
                f"{cfg.base_url}:streamQuery",
                headers=headers,
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        yield json.loads(stripped)
                    except json.JSONDecodeError:
                        continue
            return

        sse_payload = {
            "appName": cfg.app_name,
            "userId": user_id,
            "sessionId": session_id,
            "newMessage": {
                "role": "user",
                "parts": [{"text": prompt_text}],
            },
        }
        async with client.stream(
            "POST",
            f"{cfg.base_url}/run_sse",
            headers=headers,
            json=sse_payload,
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw_json = line[5:].strip()
                if not raw_json:
                    continue
                try:
                    yield json.loads(raw_json)
                except json.JSONDecodeError:
                    continue

    async def run_turn(
        self,
        *,
        user_id: str,
        session_id: str | None,
        prompt_text: str,
        reset_trip_outputs: bool = False,
    ) -> dict[str, Any]:
        """Execute a single turn against the remote Agent Runtime / ADK backend and project UI state."""
        cfg = resolve_runtime_target()
        headers = _get_gcp_bearer_headers() if cfg.mode == "agent_runtime" else {}

        t_turn_start = time.perf_counter()
        last_tick = t_turn_start
        step_map: dict[str, dict[str, Any]] = {}
        turn_spans: list[dict[str, Any]] = []
        final_text = ""

        async with httpx.AsyncClient(transport=self._transport, timeout=120.0) as client:
            resolved_session_id = await self._ensure_session(
                client, cfg, headers, user_id, session_id
            )
            state_acc = self._get_cached_state(resolved_session_id)
            if reset_trip_outputs:
                for transient_key in (
                    "guardrail_blocked",
                    "feasibility_report",
                    "verified_plan",
                    "plan_markdown",
                ):
                    state_acc.pop(transient_key, None)

            async for event in self._stream_events(
                client,
                cfg,
                headers,
                user_id=user_id,
                session_id=resolved_session_id,
                prompt_text=prompt_text,
            ):
                now = time.perf_counter()
                delta_ms = round((now - last_tick) * 1000.0, 2)
                last_tick = now

                if "error" in event and event["error"]:
                    raise RuntimeError(str(event["error"]))

                author = str(event.get("author") or "agent")
                actions = event.get("actions") or {}
                state_delta = actions.get("state_delta") or actions.get("stateDelta") or {}
                if isinstance(state_delta, dict):
                    state_acc.update(state_delta)

                if author == "user":
                    continue

                step_entry = step_map.setdefault(
                    author, {"agent": author, "text": "", "tool_calls": []}
                )
                content = event.get("content") or {}
                parts = content.get("parts") or []
                is_partial = bool(event.get("partial", False))

                for part in parts:
                    fc = part.get("function_call") or part.get("functionCall")
                    if fc and fc.get("name"):
                        fn_name = str(fc["name"])
                        if fn_name not in step_entry["tool_calls"]:
                            step_entry["tool_calls"].append(fn_name)
                        turn_spans.append(
                            {
                                "span_id": str(event.get("id") or f"fc-{len(turn_spans)}"),
                                "name": f"tool.{fn_name}",
                                "session_id": resolved_session_id,
                                "duration_ms": delta_ms,
                                "attributes": {"agent.name": author},
                            }
                        )

                    fr = part.get("function_response") or part.get("functionResponse")
                    if fr and fr.get("name"):
                        fn_name = str(fr["name"])
                        resp_obj = fr.get("response") or {}
                        if fn_name == "evaluate_trip_feasibility" and isinstance(resp_obj, dict) and "feasible" in resp_obj:
                            state_acc.setdefault("feasibility_report", resp_obj)

                    text_val = part.get("text")
                    if text_val and not is_partial:
                        step_entry["text"] = str(text_val)
                        final_text = str(text_val)

        total_ms = round((time.perf_counter() - t_turn_start) * 1000.0, 2)
        turn_spans.append(
            {
                "span_id": f"turn-{int(time.time() * 1000)}",
                "name": f"rpc.{cfg.mode}.turn",
                "session_id": resolved_session_id,
                "duration_ms": total_ms,
                "attributes": {"agent.name": cfg.display_target},
            }
        )
        existing_traces = self._session_traces.setdefault(resolved_session_id, [])
        existing_traces.extend(turn_spans)
        self._session_traces[resolved_session_id] = existing_traces[-120:]

        return {
            "session_id": resolved_session_id,
            "execution_mode": cfg.mode,
            "backend_target": cfg.display_target,
            "assistant_message": final_text,
            "guardrail_blocked": state_acc.get("guardrail_blocked"),
            "agent_steps": list(step_map.values()),
            "trip_request": state_acc.get("trip_request"),
            "feasibility_report": state_acc.get("feasibility_report"),
            "verified_plan": state_acc.get("verified_plan"),
            "plan_markdown": state_acc.get("plan_markdown"),
            "user_preferences": {
                "home_origin": state_acc.get("user:home_origin"),
                "preferred_tier": state_acc.get("user:preferred_tier"),
                "interests": state_acc.get("user:interests", []),
                "past_destinations": state_acc.get("user:past_destinations", []),
            },
            "trace_spans": self.get_traces(resolved_session_id, limit=60),
        }

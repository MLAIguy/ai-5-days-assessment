# VoyageGate — Agent Guidance (`GEMINI.md`)

## Decoupled Two-Tier Architecture
**VoyageGate** separates the AI agent runtime from the web dashboard across two clean tiers:

1. **Tier 1 — Pure Agent Backend (`voyage_gate/`):**
   * Built with **Google Agent Development Kit (ADK-Python)** and **OpenTelemetry**, packaged via **`agents-cli`** (`agents-cli-manifest.yaml`, root `Dockerfile`) for **Vertex AI Agent Runtime**.
   * Exposes ADK SSE (`/run_sse`), A2A (`/a2a/voyage_gate`), and GCP Agent Playground (`/api/stream_reasoning_engine`) endpoints via `voyage_gate/fast_api_app.py`.
   * Contains **zero** HTML/CSS/JS or frontend UI code.

2. **Tier 2 — Standalone Cloud Run Web Dashboard (`frontend/`):**
   * Lightweight FastAPI gateway (`frontend/main.py`, `frontend/runtime_client.py`, `frontend/Dockerfile`) with **zero Python imports from `voyage_gate`** (enforced by AST unit test `tests/frontend/test_frontend_gateway.py`).
   * Connects over HTTPS to Vertex AI Agent Runtime via `AGENT_RUNTIME_ID` (`:query` + `:streamQuery`) using `roles/aiplatform.user`, or to a local ADK server via `LOCAL_AGENT_URL` (`http://127.0.0.1:8000`).

## Multi-Agent Pipeline & Production Patterns (Inside `voyage_gate/`)
1. `intake_and_memory_agent` (`LlmAgent`, `low` complexity -> `gemini-3-flash-preview`) — Normalizes trip requests, persists `user:*` preferences, and schedules **non-blocking background memory consolidation** (`asyncio.create_task` in `voyage_gate/memory.py`).
2. `feasibility_evaluator_agent` (`LlmAgent`, `medium` complexity -> `gemini-4-hydrogen`) — Runs deterministic `evaluate_trip_feasibility` and `check_destination_seasonality` using strict Pydantic `BaseModel` tool schemas.
3. `feasibility_gate_orchestrator` (Custom `BaseAgent`) — Branches deterministically on `state["feasibility_report"]["feasible"]`:
   * **Infeasible (`False`):** Routes to `infeasible_advisor_agent` (`high` complexity -> `gemini-3.1-pro-preview`, `find_feasible_alternatives`) and skips scouting/planning.
   * **Feasible (`True`):** Routes to `market_scouts_parallel` (`ParallelAgent`, `low` complexity) -> `budget_audit_loop` (`LoopAgent` combining `high`-complexity `itinerary_composer_agent` + `medium`-complexity `budget_auditor_agent` with `approve_itinerary` exit escalation) -> `final_presenter_agent` (exposing Human-in-the-Loop confirmation via `place_reservation_hold` / `require_confirmation=True`).
4. **Cross-Cutting Privacy & Observability (`voyage_gate/privacy.py`, `callbacks.py`, `observability.py`):**
   * **Active In-Place PII Redaction:** Scrubs credit cards, SSNs, emails, phone numbers, and passport IDs in-place across LLM prompts, `MemoryService` entries, structured JSON logs, and OpenTelemetry spans without failing legitimate trip requests.
   * **Intent-vs-Outcome Tracing:** Records pre-execution `intent_id` + `expected_goal` before every agent/tool invocation and correlates post-execution `outcome_status` + `intent_fulfilled` in `intent_outcome_ledger` and OTel spans.

## Common Commands
* **Run all backend & frontend tests:** `make test` (`.venv/bin/pytest -v`)
* **Run pre-deploy live multi-model Gemini gate:** `make smoke` (`.venv/bin/pytest -m integration -v`)
* **Start local two-tier stack:** `make run-backend` (`:8000`) + `make run-frontend` (`:8080`)
* **Deploy Tier 1 to Vertex AI Agent Runtime:** `make deploy-backend` (`agents-cli deploy`)
* **Deploy Tier 2 to Cloud Run:** `make deploy-frontend PROJECT_ID=... AGENT_RUNTIME_ID=...`

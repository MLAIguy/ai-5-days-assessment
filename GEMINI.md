# VoyageGate — Agent Guidance (`GEMINI.md`)

## Project Overview
**VoyageGate** (`voyage_gate`) is a feasibility-first multi-agent travel planner built with **Google Agent Development Kit (ADK-Python)**, **FastAPI**, and **OpenTelemetry**, packaged and deployed with **`agents-cli` (`google-agents-cli`)**.

## Multi-Agent Pipeline
1. `intake_and_memory_agent` (`LlmAgent`) — Normalizes trip requests and manages `user:*` travel preferences across sessions (`recall_traveler_preferences`, `save_traveler_preferences`).
2. `feasibility_evaluator_agent` (`LlmAgent`) — Calls deterministic `evaluate_trip_feasibility` and `check_destination_seasonality` to verify hard cost floors (flights + multi-room lodging + 14% tax + daily meals/transit) and transit-duration viability.
3. `feasibility_gate_orchestrator` (Custom `BaseAgent`) — Branches deterministically on `state["feasibility_report"]["feasible"]`:
   - **Infeasible (`False`):** Routes to `infeasible_advisor_agent` (`find_feasible_alternatives`) and short-circuits expensive scouting/planning.
   - **Feasible (`True`):** Routes to `market_scouts_parallel` (`ParallelAgent` across flights, hotels, activities) -> `budget_audit_loop` (`LoopAgent` pairing `itinerary_composer_agent` + `budget_auditor_agent` with deterministic `audit_itinerary_budget` and `approve_itinerary` exit escalation) -> `final_presenter_agent`.

## Common Commands
- **Run offline unit, pipeline & API tests:** `.venv/bin/pytest -v`
- **Run pre-deploy live Gemini model availability check:** `.venv/bin/pytest -m integration -v`
- **Launch interactive Travel Planner Web UI:** `.venv/bin/uvicorn voyage_gate.server:app --port 8080`
- **Deploy to Vertex AI Agent Runtime:** `agents-cli deploy`
- **Run ADK evaluations:** `make eval`

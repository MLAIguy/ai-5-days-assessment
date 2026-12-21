# VoyageGate — Decoupled Multi-Agent Travel Planner

**VoyageGate** is a feasibility-first, two-tier multi-agent travel planning system built on **Google Agent Development Kit (ADK-Python)**, **A2A**, **FastAPI**, and **OpenTelemetry**, deployed across **Vertex AI Agent Runtime** (Tier 1 Backend) and **Google Cloud Run** (Tier 2 Web Dashboard).

> **Synthetic Benchmark Notice:** All route distances, airfare tiers, hotel inventories, seasonal multipliers, and local activities in this repository are **100% synthetic** and deterministic — requiring zero third-party travel API keys while enabling reproducible automated evaluation.

---

## 1. Problem & Why This Uses a Gated Multi-Agent Pipeline

### The Problem
Travelers routinely plan group trips with conflicting constraints — strict total budgets, multi-room party sizes (`ceil(travelers / 2)`), peak-season surcharges, and long-haul transit times — only to discover mid-booking that flights and rooms alone exceed their budget. Asking a single LLM prompt for a budget itinerary frequently produces hallucinated prices or line items that fail to sum below the budget cap.

### The Two-Stage Agentic Solution
1. **Stage 1 — Hard Deterministic Feasibility Gate:**
   * Computes exact minimum cost floors (`round_trip_flights * travelers` + `ceil(travelers / 2) * nights * 1.14_tax` + `daily_meals_and_transit * travelers * nights`), transit hours vs. trip duration, and seasonal advisories.
   * **If Infeasible:** Short-circuits itinerary scouting and routes to an **Infeasible Advisor Agent** that itemizes the exact shortfall and calculates **pre-verified adjustments** (target budget, off-peak date/duration shift, or alternative destinations fitting the user's exact budget).
   * **If Feasible:** Unlocks Stage 2.
2. **Stage 2 — Parallel Market Scouting & Self-Correcting Budget Audit Loop:**
   * Runs three specialist scouts concurrently via `ParallelAgent` (*Flights*, *Hotels*, *Activities*).
   * Runs a `LoopAgent` (*Itinerary Composer* + *Deterministic Budget Auditor*) up to 3 iterations. The auditor executes exact Python ledger math (`audit_itinerary_budget`) and only escalates out of the loop (`approve_itinerary`) once `flights + hotel + meals_and_transit + activities <= total_budget_usd`.

---

## 2. Decoupled Two-Tier Cloud Architecture

The frontend web dashboard (`frontend/`) and the ADK agent backend (`voyage_gate/`) are **strictly decoupled** across separate packages, containers, IAM identities, and deployment lifecycles (enforced by an AST import-isolation test in `tests/frontend/test_frontend_gateway.py`):

```mermaid
flowchart LR
    subgraph Tier2["Tier 2: Cloud Run Frontend (frontend/)"]
        Browser["Traveler Browser"] --> UIApp["FastAPI UI Gateway (512Mi)"]
        UIApp --> Client["AgentRuntimeClient (HTTPS / IAM)"]
    end

    subgraph Tier1["Tier 1: Vertex AI Agent Runtime (voyage_gate/)"]
        Client -->|":query & :streamQuery (roles/aiplatform.user)"| Runtime["voyage_gate.fast_api_app (ADK + A2A)"]
        Playground["GCP Agent Playground / A2A Peers"] --> Runtime
        Runtime --> Intake["1. intake_and_memory_agent"]
        Intake --> Feas["2. feasibility_evaluator_agent"]
        Feas --> Gate{"3. FeasibilityGateAgent"}
        Gate -->|"feasible == false"| Advisor["infeasible_advisor_agent"]
        Gate -->|"feasible == true"| Scouts["4. market_scouts_parallel (ParallelAgent)"]
        Scouts --> Loop["5. budget_audit_loop (LoopAgent)"]
        Loop --> Presenter["6. final_presenter_agent"]
    end
```

### Why Two Decoupled Tiers?
* **Least-Privilege Security Boundary:** The Cloud Run frontend holds **only** `roles/aiplatform.user` to invoke `AGENT_RUNTIME_ID`, while the ADK backend runs under its own isolated **Agent Identity** with zero UI exposure.
* **Unified Sessions & Cloud Trace:** Every trip evaluated in the Web UI executes on the same **Vertex AI Agent Runtime** as the GCP Console Playground and A2A clients — consolidating all sessions, OpenTelemetry traces, and metrics in one place.
* **Independent Scaling & Fast UI Rollouts:** `frontend/Dockerfile` installs only 6 lightweight web packages (`~150MB` image) and deploys in seconds without rebuilding the multi-agent backend container.

---

## 3. Evaluation Criteria Coverage

| Pillar | Implementation in VoyageGate |
| :--- | :--- |
| **Tool & Interface Design** | 10 strictly typed ADK `FunctionTool`s in `voyage_gate/tools/` with explicit Pydantic `BaseModel` input and output schemas (`voyage_gate/schemas.py`, zero loose `dict[str, Any]` signatures), actionable recovery guidance, `before_tool_guardrail` bounds validation, A2A v0.3/v1.0 AgentCard (`/a2a/voyage_gate/.well-known/agent-card.json`), Reasoning Engine Playground adapter, and decoupled Cloud Run 3-column Web Dashboard (`frontend/`). |
| **Context & Memory** | `VertexAiSessionService` / `InMemorySessionService`, `VertexAiMemoryBankService` / `InMemoryMemoryService`, and `GcsArtifactService` / `InMemoryArtifactService`; persistent `user:*` travel preferences across sessions; **non-blocking background memory consolidation** dispatched via `asyncio.create_task` (`voyage_gate/memory.py`) outside the main request latency path; downloadable Markdown itinerary artifacts (`itinerary_<city>.md`). |
| **Orchestration & Logic** | `SequentialAgent` + custom conditional `BaseAgent` (`FeasibilityGateAgent`) + `ParallelAgent` (`market_scouts_parallel`) + `LoopAgent` (`budget_audit_loop` with `approve_itinerary` exit escalation); **strategic task-complexity model routing** (`ModelRouter` + `ResilientGemini` fallback across `low` -> `gemini-3-flash-preview`, `medium` -> `gemini-4-hydrogen`, `high` -> `gemini-3.1-pro-preview`); **Human-in-the-Loop (HITL) execution stop** (`place_reservation_hold` with `require_confirmation=True` + `tool_context.request_confirmation`). |
| **Observability & Tracing** | OpenTelemetry `TracerProvider` (`voyage_gate/observability.py`) integrated with Google Cloud Trace and OTLP HTTP collectors; structured JSON logging; **pre-execution intent vs. post-execution outcome correlation** (`intent_id`, `expected_goal`, `outcome_status`, `intent_fulfilled` in `intent_outcome_ledger` & OTel spans); **active in-place PII redaction** (`voyage_gate/privacy.py`) scrubbing cards, SSNs, emails, phones, and passports across prompts, Memory Bank, logs, and spans without dropping legitimate user requests. |
| **Infrastructure & CI/CD** | `agents-cli-manifest.yaml` + root `Dockerfile` (Tier 1 Backend), `frontend/Dockerfile` + `deployment/terraform/` provisioning Cloud Run v2 & least-privilege `roles/aiplatform.user` IAM (Tier 2 Frontend), GitHub Actions CI (`ci.yml` building both isolated Docker images + AST decoupling check) and CD (`deploy.yml` with Workload Identity Federation + pre-deploy multi-model live smoke gate). |

---

## 4. Quickstart (Local Two-Tier Development)

### Prerequisites
* Python `3.11+` and [`uv`](https://docs.astral.sh/uv/)
* **Google Cloud Application Default Credentials** (`gcloud auth login --update-adc`) or a **Gemini API Key** (`GOOGLE_API_KEY` in `.env`)

### 1. Install Dependencies
```bash
uv sync --extra dev --extra deploy --extra eval
```

### 2. Terminal 1 — Start Tier 1 ADK Agent Backend (`:8000`)
```bash
make run-backend
# Runs: .venv/bin/uvicorn voyage_gate.fast_api_app:app --host 127.0.0.1 --port 8000 --reload
```
*(ADK Developer UI is also served at `http://127.0.0.1:8000/dev-ui`.)*

### 3. Terminal 2 — Start Tier 2 Web Dashboard (`:8080`)
```bash
make run-frontend
# Runs: LOCAL_AGENT_URL=http://127.0.0.1:8000 .venv/bin/uvicorn frontend.main:app --host 127.0.0.1 --port 8080 --reload
```
Open **http://127.0.0.1:8080** in your browser to evaluate feasible and infeasible trips, apply 1-click fixes, refine itineraries in multi-turn chat, and inspect streamed traces!

---

## 5. Testing & Evaluation

```bash
# Run all Tier 1 Backend + Tier 2 Frontend unit, pipeline, wire-protocol & AST decoupling tests
make test

# Run pre-deploy live Gemini model availability gate
make smoke

# Run ADK trajectory & response evaluation suite
make eval
```

---

## 6. Two-Tier Cloud Deployment

### Step 1 — Deploy Tier 1 Backend to Vertex AI Agent Runtime
```bash
agents-cli login -i
agents-cli deploy --deployment-target agent_runtime --project YOUR_PROJECT_ID --region us-central1
```
This writes your `remote_agent_runtime_id` (`projects/.../locations/us-central1/reasoningEngines/...`) to `deployment_metadata.json`.

### Step 2 — Deploy Tier 2 Frontend Dashboard to Cloud Run
Using `gcloud` / `Makefile`:
```bash
RUNTIME_ID=$(jq -r .remote_agent_runtime_id deployment_metadata.json)
make deploy-frontend PROJECT_ID=YOUR_PROJECT_ID AGENT_RUNTIME_ID="$RUNTIME_ID"
```
Or via **Terraform** (`deployment/terraform/`):
```bash
cd deployment/terraform
terraform init
terraform apply \
  -var="project_id=YOUR_PROJECT_ID" \
  -var="region=us-central1" \
  -var="agent_runtime_id=projects/YOUR_PROJECT_NUMBER/locations/us-central1/reasoningEngines/YOUR_ENGINE_ID" \
  -var="frontend_container_image=us-central1-docker.pkg.dev/YOUR_PROJECT_ID/voyage-gate-ui-repo/voyage-gate-ui:latest"
```

---

## 7. Repository Hierarchy

```text
ai-5-days-assessment/
├── agents-cli-manifest.yaml          # Tier 1 Agent Runtime manifest
├── Dockerfile                        # Tier 1 pure ADK backend container
├── pyproject.toml                    # Backend & test dependencies
├── Makefile                          # Unified build, test, run & two-tier deploy targets
├── voyage_gate/                      # TIER 1: Pure ADK Multi-Agent Backend
│   ├── agent.py                      # Root SequentialAgent (`root_agent` & ADK `App`)
│   ├── fast_api_app.py               # ADK + A2A + Reasoning Engine Playground server
│   ├── config.py                     # Tiered model & Vertex AI / API-key configuration
│   ├── model_router.py               # Complexity-tier routing + `ResilientGemini` fallback
│   ├── memory.py                     # Non-blocking background MemoryService consolidation
│   ├── privacy.py                    # Active in-place PII scrubber across prompts/memory/logs
│   ├── schemas.py                    # Strict Pydantic tool input/output schemas
│   ├── callbacks.py                  # Intent-vs-outcome tracing, PII scrubbing & guardrails
│   ├── observability.py              # OpenTelemetry TracerProvider & ring-buffer exporter
│   ├── agents/                       # Intake, Feasibility, Gate (BaseAgent), Scouts, Loop
│   ├── tools/                        # Catalog, floor math, search, budget auditor & HITL hold
│   └── app_utils/                    # Shared ADK services, A2A routes & Playground adapter
├── frontend/                         # TIER 2: Standalone Cloud Run Web Dashboard
│   ├── Dockerfile                    # Lightweight ~150MB 6-package frontend container
│   ├── pyproject.toml                # Standalone frontend dependencies (zero ADK coupling)
│   ├── main.py                       # FastAPI UI gateway (/api/plan, /api/chat, /api/traces)
│   ├── runtime_client.py             # HTTPS `:streamQuery` & `/run_sse` streaming client
│   └── static/                       # Zero-build single-page Travel Planner UI
├── deployment/terraform/             # Cloud Run v2 + least-privilege `roles/aiplatform.user` IAM
├── eval/                             # ADK EvalSet & EvalConfig suite
├── tests/
│   ├── backend/                      # Catalog, auditor, guardrails, OTel, ADK pipeline & smoke
│   └── frontend/                     # AST zero-coupling check + `:streamQuery` & `/run_sse` tests
└── .github/workflows/                # CI (both Docker builds + pytest) & Two-Tier WIF CD
```

# VoyageGate — Feasibility-First Multi-Agent Travel Planner

**VoyageGate** is a multi-agent travel planning application built on **Google Agent Development Kit (ADK-Python)**, **FastAPI**, and **OpenTelemetry**, with deployment automation via **`agents-cli`** (Vertex AI Agent Runtime & Cloud Run) and **Terraform**.

> **Synthetic Benchmark Notice:** All route distances, airfare tiers, hotel inventories, seasonal multipliers, and local activities in this repository are **100% synthetic** and deterministic — requiring zero third-party travel API keys while enabling reproducible automated evaluation.

---

## 1. Problem & Why This Needs a Multi-Agent Architecture

### The Problem
Travelers routinely attempt to plan group trips with conflicting constraints — strict total budgets, multi-room party sizes, peak-season pricing, and long-haul flight times — only to discover mid-booking that flights and hotel rooms alone exceed their budget. Conversely, asking a single LLM call for a budget itinerary frequently produces hallucinated fares, ignores room-occupancy math (`ceil(travelers / 2)`), or outputs line items whose sum exceeds the stated cap.

### The VoyageGate Two-Stage Solution
Instead of relying on single-shot text generation for pricing arithmetic, VoyageGate enforces a **two-stage gated multi-agent pipeline**:

1. **Stage 1 — Hard Deterministic Feasibility Gate:**
   * Computes exact minimum cost floors (`round_trip_flights * travelers` + `ceil(travelers / 2) * nights * 1.14_tax` + `daily_meals_and_transit * travelers * nights`) alongside one-way flight transit duration vs. stay length and seasonal advisories.
   * **If Infeasible:** Short-circuits itinerary scouting and delegates to an **Infeasible Advisor Agent** that itemizes the exact shortfall and computes **pre-verified adjustments** (target budget, off-peak date/duration shift, or alternative destinations that fit the user's exact budget).
   * **If Feasible:** Unlocks Stage 2.
2. **Stage 2 — Parallel Market Scouting & Self-Correcting Budget Audit Loop:**
   * Runs three specialist scouts concurrently via `ParallelAgent` (*Flights*, *Hotels*, *Activities*).
   * Runs a `LoopAgent` (*Itinerary Composer* + *Deterministic Budget Auditor*) up to 3 iterations. The auditor executes exact Python ledger math (`audit_itinerary_budget`) and only triggers loop exit (`approve_itinerary` with `escalate = True` + Markdown artifact export) once `flights + hotel + meals_and_transit + activities <= total_budget_usd`.

---

## 2. Architecture

```mermaid
flowchart TD
    UI["Interactive Web UI (Form + Presets + Chat + Trace)"] --> FastAPI["FastAPI Server (voyage_gate.fast_api_app)"]
    Playground["GCP Agent Playground / A2A Clients"] --> FastAPI
    FastAPI --> Root["voyage_gate_coordinator (SequentialAgent)"]

    Root --> Intake["1. intake_and_memory_agent (LlmAgent + PII Guardrail)"]
    Intake -->|"Recalls & saves user:* preferences"| Feas["2. feasibility_evaluator_agent (LlmAgent + Floor Tools)"]
    Feas -->|"Writes state['feasibility_report']"| Gate{"3. FeasibilityGateAgent (Custom BaseAgent)"}

    Gate -->|"feasible == false"| Advisor["infeasible_advisor_agent (Shortfall + Verified Fixes)"]

    Gate -->|"feasible == true"| Scouts["4. market_scouts_parallel (ParallelAgent)"]
    Scouts --> FS["flight_scout_agent"]
    Scouts --> HS["hotel_scout_agent"]
    Scouts --> AS["activity_scout_agent"]

    FS --> Loop["5. budget_audit_loop (LoopAgent, max_iterations=3)"]
    HS --> Loop
    AS --> Loop

    Loop --> Composer["itinerary_composer_agent"]
    Composer --> Auditor["budget_auditor_agent (audit_itinerary_budget + approve_itinerary)"]
    Auditor -->|"Over budget -> swap hints"| Composer
    Auditor -->|"Verified <= budget (escalate=True)"| Presenter["6. final_presenter_agent + Markdown Artifact"]
```

---

## 3. Evaluation Criteria Coverage

| Pillar | Implementation in VoyageGate |
| :--- | :--- |
| **Tool & Interface Design** | 9 strongly typed ADK `FunctionTool`s in `voyage_gate/tools/` with docstrings & deterministic pricing/ledger math; `before_tool_guardrail` argument bounds checking; unified FastAPI app serving a custom 3-column Web UI (`/`), REST API (`/api/plan`, `/api/chat`), ADK Dev UI (`/dev-ui`), A2A AgentCard (`/a2a/voyage_gate/.well-known/agent-card.json`), and Agent Runtime Playground proxy routes. |
| **Context & Memory** | Shared `SessionService` (`VertexAiSessionService` on Agent Runtime / `InMemorySessionService` locally), `InMemoryMemoryService`, and `ArtifactService` (`GcsArtifactService` / `InMemoryArtifactService`); persistent `user:*` travel preferences across sessions; downloadable Markdown itinerary artifacts (`itinerary_<city>.md`). |
| **Orchestration & Logic** | Combines `SequentialAgent`, custom conditional `BaseAgent` (`FeasibilityGateAgent`), `ParallelAgent` (`market_scouts_parallel`), and `LoopAgent` (`budget_audit_loop` with `approve_itinerary` escalation), plus `before_model_guardrail` blocking accidental PII (credit cards, SSNs) and prompt-injection attempts. |
| **Observability & Tracing** | OpenTelemetry `TracerProvider` (`voyage_gate/observability.py`) compatible with Google Cloud Trace (`--otel_to_cloud` / `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true`) and OTLP HTTP collectors, structured JSON logs, in-memory `RingBufferSpanExporter` powering the Web UI's **Live Trace** inspector, and an ADK evaluation suite (`eval/`). |
| **Infrastructure & CI/CD** | `agents-cli-manifest.yaml`, multi-stage non-root `Dockerfile`, Terraform IaC (`deployment/terraform/` for Cloud Run v2, Artifact Registry, least-privilege IAM), GitHub Actions CI (`.github/workflows/ci.yml`: Ruff + Pytest + Docker build) and CD (`.github/workflows/deploy.yml`: Workload Identity Federation + pre-deploy live model smoke gate + `agents-cli deploy`). |

---

## 4. Quickstart

### Prerequisites
* Python `3.11+` and [`uv`](https://docs.astral.sh/uv/)
* Either **Google Cloud Application Default Credentials** (`gcloud auth login --update-adc`) or a **Gemini API Key** (`GOOGLE_API_KEY` in `.env`)

### 1. Install Dependencies
```bash
uv sync --extra dev --extra deploy --extra eval
```

### 2. Configure Credentials (Optional if `gcloud` ADC is already active)
```bash
cp .env.example .env
# Edit .env to set GOOGLE_API_KEY, OR rely on active Google Cloud ADC
```

### 3. Launch the Interactive Web UI
```bash
.venv/bin/uvicorn voyage_gate.server:app --host 127.0.0.1 --port 8080 --reload
```
Open **http://127.0.0.1:8080** in your browser:
* Click **Feasible Lisbon · \$4,500** or **Tight Tokyo · \$3,900** to watch Stage 1 pass, parallel scouts execute, and Stage 2 present an itemized budget breakdown + downloadable `.md` itinerary.
* Click **Infeasible Paris (4 ppl · \$2,200)** to watch Stage 1 block itinerary generation, show the itemized 2-room + 4-flight floor shortfall, and offer 1-click **"Apply & Re-Run"** adjustments.
* Open the **Live Trace** tab on the right to inspect sub-agent tool executions and OpenTelemetry spans in real time.

*(ADK's developer playground is also served simultaneously at `http://127.0.0.1:8080/dev-ui`.)*

---

## 5. Testing & Evaluation

### Offline Unit, Multi-Agent Pipeline & FastAPI Tests
Runs deterministically in ~1.5s with zero network calls or API keys required:
```bash
.venv/bin/pytest -v
```

### Pre-Deploy Live Model Availability Gate
Verifies that `VOYAGE_MODEL` responds `200 OK` on the target Vertex AI / Gemini endpoint prior to building containers:
```bash
.venv/bin/pytest -m integration -v
```

### ADK Trajectory & Response Evaluation
```bash
make eval
```

---

## 6. Cloud Deployment

### Option A: Vertex AI Agent Runtime (`agents-cli`)
```bash
agents-cli login -i
agents-cli deploy --project YOUR_PROJECT_ID --region us-central1
```

### Option B: Cloud Run via Terraform
```bash
cd deployment/terraform
terraform init
terraform apply \
  -var="project_id=YOUR_PROJECT_ID" \
  -var="region=us-central1" \
  -var="container_image=us-central1-docker.pkg.dev/YOUR_PROJECT_ID/voyage-gate-repo/voyage-gate:latest"
```

---

## 7. Repository Structure

```text
├── agents-cli-manifest.yaml     # agents-cli lifecycle & Agent Runtime manifest
├── Dockerfile                   # Production Python 3.12 non-root container
├── Makefile                     # Common dev, test, smoke, eval & deploy targets
├── pyproject.toml               # Dependencies, pytest markers & Ruff config
├── voyage_gate/
│   ├── agent.py                 # Root SequentialAgent (`root_agent` & ADK `App`)
│   ├── fast_api_app.py          # Unified FastAPI app (Web UI + ADK + A2A + Playground)
│   ├── server.py                # Custom REST endpoints (/api/plan, /api/chat, /api/traces)
│   ├── config.py                # Environment & ADC auto-detection
│   ├── schemas.py               # Pydantic data contracts
│   ├── callbacks.py             # PII/prompt-injection guardrails & tool OTel hooks
│   ├── observability.py         # OpenTelemetry TracerProvider & ring-buffer exporter
│   ├── agents/                  # Intake, Feasibility, Gate (BaseAgent), Scouts, Loop
│   ├── tools/                   # Synthetic catalog, floor math, search, budget auditor, memory
│   ├── app_utils/               # Shared ADK services, A2A routes & Reasoning Engine adapter
│   └── static/                  # Zero-build single-page Travel Planner UI
├── eval/                        # ADK EvalSet & EvalConfig definitions
├── tests/                       # Unit, mock-LLM pipeline, FastAPI, eval schema & live smoke tests
├── deployment/terraform/        # Cloud Run v2, Artifact Registry & least-privilege IAM
└── .github/workflows/           # CI (lint + test + Docker build) & CD (WIF + deploy)
```

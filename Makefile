.PHONY: install test test-backend test-frontend smoke lint run-backend run-frontend playground preflight deploy-backend deploy-frontend eval

UV ?= uv
REGION ?= us-central1
PROJECT_ID ?= demo-project

install:
	$(UV) sync --extra dev --extra deploy --extra eval

test:
	.venv/bin/pytest -v --cov=voyage_gate --cov=frontend --cov-report=term-missing

test-backend:
	.venv/bin/pytest tests/backend -v

test-frontend:
	.venv/bin/pytest tests/frontend -v

smoke:
	.venv/bin/pytest -m integration -v

lint:
	.venv/bin/ruff check voyage_gate frontend tests

# Local Tier 1: ADK Agent API Server on :8000
run-backend:
	.venv/bin/uvicorn voyage_gate.fast_api_app:app --host 127.0.0.1 --port 8000 --reload

# Local Tier 2: Decoupled Web UI Gateway on :8080 (points at LOCAL_AGENT_URL or AGENT_RUNTIME_ID)
run-frontend:
	LOCAL_AGENT_URL=$${LOCAL_AGENT_URL:-http://127.0.0.1:8000} .venv/bin/uvicorn frontend.main:app --host 127.0.0.1 --port 8080 --reload

playground:
	DO_NOT_TRACK=1 .venv/bin/agents-cli playground

preflight: test smoke
	DO_NOT_TRACK=1 .venv/bin/agents-cli deploy --dry-run --project $(PROJECT_ID) --region $(REGION) --no-confirm-project

deploy-backend: preflight
	DO_NOT_TRACK=1 .venv/bin/agents-cli deploy --deployment-target agent_runtime --region $(REGION) --no-confirm-project

deploy-frontend:
	@test -n "$(PROJECT_ID)" || (echo "Usage: make deploy-frontend PROJECT_ID=<gcp-project> AGENT_RUNTIME_ID=<runtime-id>" && exit 1)
	@test -n "$(AGENT_RUNTIME_ID)" || (echo "Usage: make deploy-frontend PROJECT_ID=<gcp-project> AGENT_RUNTIME_ID=<runtime-id>" && exit 1)
	gcloud run deploy voyage-gate-ui \
		--source . \
		--dockerfile frontend/Dockerfile \
		--project $(PROJECT_ID) \
		--region $(REGION) \
		--memory 512Mi \
		--set-env-vars "GOOGLE_CLOUD_PROJECT=$(PROJECT_ID),GOOGLE_CLOUD_REGION=$(REGION),AGENT_RUNTIME_ID=$(AGENT_RUNTIME_ID)"

eval:
	.venv/bin/adk eval voyage_gate eval/voyage_gate.evalset.json --config_file_path eval/test_config.json --print_detailed_results

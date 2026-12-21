.PHONY: install test smoke lint run-ui playground preflight deploy eval

UV ?= uv

install:
	$(UV) sync --extra dev --extra deploy --extra eval

test:
	.venv/bin/pytest -v --cov=voyage_gate --cov-report=term-missing

smoke:
	.venv/bin/pytest -m integration -v

lint:
	.venv/bin/ruff check voyage_gate tests

run-ui:
	.venv/bin/uvicorn voyage_gate.server:app --host 0.0.0.0 --port 8080 --reload

playground:
	DO_NOT_TRACK=1 .venv/bin/agents-cli playground

preflight: test smoke
	DO_NOT_TRACK=1 .venv/bin/agents-cli deploy --dry-run --no-confirm-project

deploy: preflight
	DO_NOT_TRACK=1 .venv/bin/agents-cli deploy --no-confirm-project

eval:
	.venv/bin/adk eval voyage_gate eval/voyage_gate.evalset.json --config_file_path eval/test_config.json --print_detailed_results

.PHONY: install dev lint format typecheck test check

install:        ## Install deps (incl. dev)
	uv sync

dev:            ## Run the API with auto-reload (console transport, docs at /docs)
	uv run uvicorn app.main:app --reload --ws none

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy app

test:
	uv run pytest -q

check: lint typecheck test   ## Everything CI runs

# Load .env (OpenRouter key) only if it exists, so sync/auth work without it.
ENV := $(if $(wildcard .env),--env-file .env,)

.PHONY: run install auth sync insights test lint

run:        ## Start the dashboard (default)
	uv run $(ENV) streamlit run src/app.py

install:    ## Install dependencies
	uv sync

auth:       ## One-time Google sign-in (repeat when the 7-day token expires)
	uv run python src/auth.py

sync:       ## Pull new data into health.db
	uv run python src/sync.py

insights:   ## Generate an insight in the terminal
	uv run $(ENV) python src/insights.py

test:
	uv run python src/test_insights.py

lint:       ## Ruff format + lint
	uv run ruff format .
	uv run ruff check .

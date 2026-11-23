# Personal OS — common tasks. Local Postgres is assumed at localhost:5432 (or use `make up`).
SHELL := /bin/bash
DB_URL ?= postgresql+asyncpg://localhost:5432/command_center
BACKEND := cd backend &&
FRONTEND := cd frontend &&

.PHONY: install dev api web worker redis up down migrate revision seed reindex vapid encryption-key bench test test-backend test-frontend e2e lint format gen-client backup check

install:            ## install backend and frontend dependencies
	$(BACKEND) uv sync
	$(FRONTEND) npm ci

dev:                ## run API (:8000) and web (:3000) together
	@trap 'kill 0' INT TERM; $(MAKE) api & $(MAKE) web & wait

api:
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run uvicorn app.main:app --reload --port 8000

web:
	$(FRONTEND) API_INTERNAL_URL=http://127.0.0.1:8000 npm run dev

worker:             ## Celery worker + beat (background re-planning); needs Redis (`make redis`)
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run celery -A app.worker worker --beat --loglevel=INFO --concurrency=1

redis:              ## just Redis, in Docker, for `make worker`
	docker compose up -d redis

up:                 ## full stack in Docker (db, api, web)
	docker compose up --build -d

down:
	docker compose down

migrate:            ## apply migrations
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run alembic upgrade head

revision:           ## new migration: make revision m="add foo"
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run alembic revision --autogenerate -m "$(m)"

seed:               ## demo data (demo@example.com / demo-password-123)
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run python -m scripts.seed --reset

reindex:            ## rebuild the knowledge index (notes, journal, documents); unchanged chunks are kept
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run python -m scripts.reindex

vapid:              ## generate Web Push keys for backend/.env
	$(BACKEND) uv run python -m scripts.vapid

encryption-key:     ## generate ENCRYPTION_KEY for backend/.env (integration credentials)
	$(BACKEND) uv run python -m scripts.encryption_key

bench:              ## time the heaviest endpoints on the seeded demo account
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run python -m scripts.bench

test: test-backend test-frontend   ## all unit/integration tests

test-backend:       ## pytest against a real Postgres (command_center_test)
	$(BACKEND) uv run pytest -q

test-frontend:
	$(FRONTEND) npm test

e2e:                ## Playwright journey (own DB + servers on :8010/:3010)
	$(FRONTEND) npx playwright test

lint:               ## ruff, mypy, import-linter, alembic drift; eslint, tsc, prettier
	$(BACKEND) uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
	$(BACKEND) DATABASE_URL=$(DB_URL) uv run alembic check
	$(FRONTEND) npm run lint && npm run typecheck && npm run format:check

format:
	$(BACKEND) uv run ruff check --fix . && uv run ruff format .
	$(FRONTEND) npm run format

gen-client:         ## regenerate the typed API client from FastAPI's OpenAPI
	$(BACKEND) PYTHONPATH=. uv run python scripts/export_openapi.py ../frontend/openapi.json
	$(FRONTEND) npm run gen:api

backup:             ## pg_dump with rotation into ./backups
	DATABASE_URL=$(DB_URL) scripts/backup.sh

check: lint test    ## everything CI runs except e2e

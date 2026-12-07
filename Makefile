SHELL := /bin/zsh
PY := uv run

TICKERS ?= LLY
LIMIT ?= 20
ROOTS ?= anchor_demand:imaging_mri
DEPTH ?= 6
MAX_NODES ?= 200
REVIEW_LIMIT ?= 30

.PHONY: help setup db-up db-down db-wait migrate reset universe universe-report \
        ingest-sec ingest-healthcare ingest-fred prices regime pilot phase1 \
        graph-seed graph-compute graph extract extract-report graph-review \
        report test lint fmt doctor

help:
	@echo "setup              install python deps"
	@echo "db-up              start local Postgres (port 5433)"
	@echo "migrate            apply sql migrations"
	@echo "universe           load and map data/universe/USmarkcapCompanies.csv"
	@echo "universe-report    coverage + unmapped names"
	@echo "ingest-sec         TICKERS='LLY MRK' make ingest-sec"
	@echo "ingest-healthcare  top N healthcare names (LIMIT=20)"
	@echo "ingest-fred        macro series"
	@echo "prices             daily ETFs for regimes/labels"
	@echo "regime             fit, validate and publish regime snapshots"
	@echo "pilot              migrate + universe + 20 names + FRED"
	@echo "phase1             pilot + prices + regime"
	@echo "graph-seed         load hand-authored chain templates (config/graph/)"
	@echo "graph-compute      traverse chains and score chokepoints"
	@echo "graph              graph-seed + graph-compute + report"
	@echo "extract            ROOTS='...' recursive USGS/openFDA/SEC expansion"
	@echo "extract-report     extraction coverage and stop reasons"
	@echo "graph-review       list hypothesis edges awaiting review"
	@echo "test / lint / fmt  quality gates"
	@echo "doctor             check DB, dirs, SEC, FRED"

setup:
	uv sync

db-up:
	docker compose -f infra/docker-compose.yml up -d

db-down:
	docker compose -f infra/docker-compose.yml down

db-wait:
	@echo "waiting for postgres..."
	@until docker compose -f infra/docker-compose.yml exec -T postgres pg_isready -U ii -d ii >/dev/null 2>&1; do sleep 1; done
	@echo "postgres ready"

migrate:
	$(PY) ii db migrate

reset:
	$(PY) ii db reset --yes

universe:
	$(PY) ii universe load

universe-report:
	$(PY) ii universe report

ingest-sec:
	$(PY) ii ingest sec $(TICKERS)

ingest-healthcare:
	$(PY) ii ingest healthcare --limit $(LIMIT)

ingest-fred:
	$(PY) ii ingest fred

prices:
	$(PY) ii ingest prices

regime:
	$(PY) ii regime run

pilot: migrate universe ingest-healthcare ingest-fred prices

phase1: pilot regime

graph-seed:
	$(PY) ii graph seed all

graph-compute:
	$(PY) ii graph compute --yes --depth 6

graph: graph-seed graph-compute
	$(PY) ii graph report

extract:
	$(PY) ii extract run $(ROOTS) --max-depth $(DEPTH) --max-nodes $(MAX_NODES)

extract-report:
	$(PY) ii extract report

graph-review:
	$(PY) ii graph review --limit $(REVIEW_LIMIT)

test:
	$(PY) pytest

lint:
	$(PY) ruff check src tests

fmt:
	$(PY) ruff format src tests

doctor:
	$(PY) ii doctor --network

# TARGET=full works on real data under data/; TARGET=fixture uses the synthetic fixture
# and writes only under build/demo/.
TARGET ?= full
export ADFORGE_TARGET := $(TARGET)

UV := uv run
PY := $(UV) python -m
DBT := DBT_PROFILES_DIR=dbt $(UV) dbt
DBT_ARGS := --project-dir dbt --target $(TARGET)
ifeq ($(TARGET),fixture)
# --target-path is relative to the dbt project; --log-path to the working directory.
DBT_ARGS += --target-path ../build/demo/dbt/target --log-path build/demo/dbt/logs
endif

.PHONY: help setup check lint format sqllint test check-env fixture demo ingest build datasets \
	generate-mock score load-runs gate estimate download-weights label-queue label-app export-labels report spend

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

setup: ## Install dependencies
	uv sync

check: lint sqllint test ## Lint Python and SQL, run unit tests

lint:
	$(UV) ruff check .
	$(UV) ruff format --check .

format: ## Format and autofix Python
	$(UV) ruff format .
	$(UV) ruff check --fix .

sqllint:
	$(UV) sqlfluff lint dbt/models dbt/macros dbt/tests

test:
	$(UV) pytest

check-env: ## Show which secrets are set (never their values)
	@$(PY) adforge.check_env

fixture: ## Regenerate the synthetic fixture in tests/fixtures/
	$(PY) adforge.fixtures

demo: ## Whole pipeline on the synthetic fixture with the mock generator (no GPU, network, or keys)
	rm -rf build/demo
	$(MAKE) ingest build datasets generate-mock score load-runs gate report TARGET=fixture

ingest: ## Download (full) or copy (fixture) raw files and convert them to Parquet
	$(PY) adforge.ingest

build: ## dbt build of products, briefs, splits, and datasets, with tests
	$(DBT) build $(DBT_ARGS) --select tag:data --indirect-selection cautious

datasets: ## Freeze sampled datasets and canary_v1 with manifests and data cards
	$(PY) adforge.datasets.export
	$(PY) adforge.datasets.canaries

generate-mock:
	for model in mock-a mock-b; do for ds in eval_test_v1 train_pool_v1; do \
		$(PY) adforge.generate.run --model $$model --gpu mock --dataset $$ds || exit 1; done; done

score: ## Rule checks on every generated ad and canary
	$(PY) adforge.scoring.score

load-runs: ## dbt build of runs, generations, metrics, and cost marts, with tests
	$(DBT) build $(DBT_ARGS) --select tag:results

gate: ## Canary gate: every metric must catch its planted errors
	$(PY) adforge.scoring.canary_gate

label-queue: ## Build the rating queue (eval pairs, hidden gold pairs, blind repeats)
	$(PY) adforge.labeling.queue

label-app: ## Rating app at http://localhost:8000
	$(UV) uvicorn adforge.labeling.app:app --port 8000

export-labels: ## Write labels, repeats, and human verdicts CSVs to exports/
	$(PY) adforge.labeling.export

report: ## Regenerate results.json, charts, README.md, and docs/PROJECT_REPORT.md (templates in src/adforge/report/)
	$(PY) adforge.report

spend: ## Actual Modal spend from the billing report (needs network)
	$(PY) adforge.generate.spend --since 2026-11-05

download-weights: ## Cache both models' weights in the Modal Volume (CPU only)
	$(PY) adforge.generate.modal_runner download --model qwen3-4b
	$(PY) adforge.generate.modal_runner download --model granite-3.3-8b

estimate: ## Cost estimate, e.g. make estimate GPU=L4 N=120
	$(UV) python src/adforge/generate/estimate_cost.py --gpu $(GPU) --requests $(N) --budget 3

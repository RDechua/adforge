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
	generate-mock estimate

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
	$(MAKE) ingest build datasets generate-mock TARGET=fixture

ingest: ## Download (full) or copy (fixture) raw files and convert them to Parquet
	$(PY) adforge.ingest

build: ## dbt build of products, briefs, splits, and datasets, with tests
	$(DBT) build $(DBT_ARGS) --select tag:data

datasets: ## Freeze sampled datasets with manifests and data cards
	$(PY) adforge.datasets.export

generate-mock:
	$(PY) adforge.generate.run --model mock --gpu mock --dataset eval_test_v1
	$(PY) adforge.generate.run --model mock --gpu mock --dataset train_pool_v1

estimate: ## Cost estimate, e.g. make estimate GPU=L4 N=120
	$(UV) python src/adforge/generate/estimate_cost.py --gpu $(GPU) --requests $(N) --budget 3

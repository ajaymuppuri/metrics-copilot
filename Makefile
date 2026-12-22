# Metrics Copilot: install, the eval lake, checks, tests and git hooks. Phase 0 (docs/plan.md)
# adds the eval run here.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

LOCAL_BIN := $(HOME)/.local/bin
UV := $(or $(shell command -v uv 2>/dev/null),$(LOCAL_BIN)/uv)

# Which folder of deployments/ to work on (ADR-0016).
DEPLOYMENT ?= metrics-platform
DEPLOYMENT_DIR := deployments/$(DEPLOYMENT)
# The data platform's checkout: our own clone, or an existing one with METRICS_PLATFORM_DIR=<path>.
PLATFORM_DIR := $(abspath $(or $(METRICS_PLATFORM_DIR),data/platform))
EVAL_LAKE_DIR := $(abspath data/eval-lake)

.PHONY: help install platform eval-lake test lint format hooks readme

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Create .venv with the locked packages and install the git hook (needs uv)
	$(UV) sync --frozen
	@$(MAKE) --no-print-directory hooks

platform: ## Clone and install the data platform at its pinned commit (METRICS_PLATFORM_DIR=<path> uses yours)
ifeq ($(METRICS_PLATFORM_DIR),)
	$(UV) run --frozen python scripts/checkout_platform.py $(DEPLOYMENT_DIR) $(PLATFORM_DIR)
else
	@echo "Using the checkout at $(PLATFORM_DIR)"
endif

eval-lake: platform ## Build data/eval-lake from the platform's fixtures, if its commit changed (FORCE=1 rebuilds)
	$(UV) run --frozen python $(DEPLOYMENT_DIR)/build_lake.py $(PLATFORM_DIR) $(EVAL_LAKE_DIR) $(if $(filter 1,$(FORCE)),--force)

test: lint eval-lake ## Lint, check the README table, build the eval lake and run the tests
	$(UV) run --frozen python scripts/update_readme_packages.py --check
	METRICS_PLATFORM_DIR=$(PLATFORM_DIR) EVAL_LAKE_DIR=$(EVAL_LAKE_DIR) $(UV) run --frozen pytest -q

lint: ## Check the Markdown links, and Python lint rules and formatting
	python3 scripts/check_links.py
	$(UV) run --frozen ruff check .
	$(UV) run --frozen ruff format --check .

format: ## Auto-format and fix lint issues
	$(UV) run --frozen ruff format .
	$(UV) run --frozen ruff check --fix .

hooks: ## Install the git pre-commit hook that runs make lint on every commit
	@if git rev-parse --git-dir >/dev/null 2>&1; then \
		$(UV) run --frozen pre-commit install --allow-missing-config; \
	else \
		echo "Not a git checkout: no pre-commit hook installed."; \
	fi

readme: ## Regenerate the README package table from uv.lock
	$(UV) run --frozen python scripts/update_readme_packages.py

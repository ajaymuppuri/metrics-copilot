# Metrics Copilot: install, checks, tests and git hooks. Phase 0 (docs/plan.md) adds the
# eval run here.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

LOCAL_BIN := $(HOME)/.local/bin
UV := $(or $(shell command -v uv 2>/dev/null),$(LOCAL_BIN)/uv)

.PHONY: help install test lint format hooks readme

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Create .venv with the locked packages and install the git hook (needs uv)
	$(UV) sync --frozen
	@$(MAKE) --no-print-directory hooks

test: lint ## Lint, check the README table and run the tests
	$(UV) run --frozen python scripts/update_readme_packages.py --check
	$(UV) run --frozen pytest -q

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

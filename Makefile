# Metrics Copilot: checks and git hooks. Phase 0 (docs/plan.md) adds install, the eval run
# and pytest here; until then `make test` only checks the docs.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

LOCAL_BIN := $(HOME)/.local/bin
UV := $(or $(shell command -v uv 2>/dev/null),$(LOCAL_BIN)/uv)

.PHONY: help install test lint hooks

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: hooks ## Install the git hook (Phase 0 adds the Python environment)

test: lint ## Lint and run tests (for now: the docs checks)

lint: ## Check that every relative link in the Markdown files resolves
	python3 scripts/check_links.py

hooks: ## Install the git pre-commit hook that runs make lint on every commit
	@if git rev-parse --git-dir >/dev/null 2>&1; then \
		$(UV) tool run pre-commit install --allow-missing-config; \
	else \
		echo "Not a git checkout: no pre-commit hook installed."; \
	fi

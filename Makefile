# Metrics Copilot: install, the data platform, the eval files, the eval run, checks, tests and git
# hooks.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

LOCAL_BIN := $(HOME)/.local/bin
UV := $(or $(shell command -v uv 2>/dev/null),$(LOCAL_BIN)/uv)

# Which folder of deployments/ to work on (ADR-0016).
DEPLOYMENT ?= metrics-platform
DEPLOYMENT_DIR := deployments/$(DEPLOYMENT)
# The question for `make ask`. Exported, so the recipe reads it from the environment and quotes in it
# can't break the command. `value` keeps make from expanding a `$` in it.
Q ?=
override Q := $(value Q)
export Q
# Which MCP server `make ask` and `make eval` give Claude: this repo's, or `platform`'s own.
SERVER := copilot
override SERVER := $(value SERVER)
export SERVER
.PHONY: help install platform connect ask evals-check judge-check test lint format hooks readme

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Create .venv with the locked packages and install the git hook (needs uv)
	$(UV) sync --frozen
	@$(MAKE) --no-print-directory hooks

platform: ## Check out the data platform at its pinned commit into data/platform and build its lake
	PYTHONPATH=packages $(UV) run --frozen python scripts/checkout_platform.py $(DEPLOYMENT_DIR) data/platform

connect: ## Show the data platform's checkout and lake (METRICS_PLATFORM_DIR=<path> picks another)
	PYTHONPATH=packages $(UV) run --frozen python -m evals.platform $(DEPLOYMENT_DIR)

TO :=
override TO := $(value TO)
export TO
.PHONY: platform-diff
platform-diff: ## Report what changed in the data platform since the pinned commit (TO=<commit>; builds two lakes)
	@PYTHONPATH=packages $(UV) run --frozen python -m evals.platform_diff $(DEPLOYMENT_DIR) --to "$$TO"

.PHONY: references-check
references-check: ## Check every eval's reference on the connected lake (no Claude)
	@PYTHONPATH=packages $(UV) run --frozen python -m evals.reference_check $(DEPLOYMENT_DIR)

ask: graph ## Ask Claude one question with the MCP server's tools (Q="..." [SERVER=platform]; uses your Claude plan)
	@PYTHONPATH=packages $(UV) run --frozen python -m evals.agent $(DEPLOYMENT_DIR) "$$SERVER" "$$SETUP" "$$Q"

.PHONY: chat web usage
chat: graph ## Chat with the copilot in Claude Code, and log what each question used ([SETUP=single|checked USER_ID=<user>]; uses your Claude plan)
	@PYTHONPATH=packages $(UV) run --frozen python -m agents.chat $(DEPLOYMENT_DIR) "$$SETUP" "$$USER_ID"

web: graph ## Open a page on this computer to ask the copilot ([USER_ID=<user>]; uses your Claude plan)
	@PYTHONPATH=packages $(UV) run --frozen python -m web.server $(DEPLOYMENT_DIR) "$$USER_ID"

usage: ## What your own questions used, per day and setup (from data/usage.jsonl)
	@$(UV) run --frozen python packages/agents/usage.py summary data/usage.jsonl

# A folder of saved conversations, if it isn't this checkout's data/web-threads.
THREADS :=
override THREADS := $(value THREADS)
export THREADS
.PHONY: follow-ups
follow-ups: ## List what you asked after a warning of missing rows, to make checks of it ([THREADS=<folder>]; no Claude)
	@PYTHONPATH=packages $(UV) run --frozen python -m web.follow_ups $(DEPLOYMENT_DIR) "$$THREADS"

# The user `make chat` and `make web` ask as, and `make mcp-config` puts in the entry. `:=`, like the options of `make eval`.
USER_ID :=
override USER_ID := $(value USER_ID)
export USER_ID

.PHONY: mcp mcp-config
mcp: ## Run the copilot's MCP server on stdio (Claude normally starts it; see docs/claude-setup.md)
	@$(UV) run --frozen python packages/copilot/server.py $(DEPLOYMENT_DIR)

mcp-config: ## Print the copilot's entry for claude_desktop_config.json ([USER_ID=<user>])
	@$(UV) run --frozen python packages/copilot/server.py $(DEPLOYMENT_DIR) --config "$$USER_ID"

.PHONY: graph
graph: ## Build data/context.duckdb, the knowledge graph, and count its nodes and edges
	@PYTHONPATH=packages $(UV) run --frozen python -m copilot.graph $(DEPLOYMENT_DIR)

evals-check: ## Validate every eval file and count them by category and status
	PYTHONPATH=packages $(UV) run --frozen python -m evals.spec $(DEPLOYMENT_DIR)

judge-check: ## Run the real judge on tests/judge_cases.yaml (uses your Claude plan)
	@PYTHONPATH=packages $(UV) run --frozen python -m evals.judge tests/judge_cases.yaml

# The options of `make eval` and `make eval-compare`. `:=`, so that a variable of the same name in
# the environment, such as NAME, doesn't set one.
MODEL :=
RUNS := 1
LIMIT :=
ONLY :=
DRAFTS :=
SETUP := single
NAME :=
CONTEXT_OFF :=
A :=
B :=
NAMES :=
# Passed on like Q, so a `$` or a quote in one can't break or add to the command.
override MODEL := $(value MODEL)
override RUNS := $(value RUNS)
override LIMIT := $(value LIMIT)
override ONLY := $(value ONLY)
override DRAFTS := $(value DRAFTS)
override SETUP := $(value SETUP)
override NAME := $(value NAME)
override CONTEXT_OFF := $(value CONTEXT_OFF)
override A := $(value A)
override B := $(value B)
override NAMES := $(value NAMES)
export MODEL RUNS LIMIT ONLY DRAFTS SETUP NAME CONTEXT_OFF A B NAMES
.PHONY: eval eval-compare

eval: graph ## Run the approved evals and write a report ([SERVER= SETUP=single|checked MODEL= RUNS= LIMIT= ONLY=id,.. DRAFTS=1 CONTEXT_OFF=piece,.. NAME=]; uses your Claude plan)
	@PYTHONPATH=packages $(UV) run --frozen python -m evals.run $(DEPLOYMENT_DIR) --server "$$SERVER" --setup "$$SETUP" --runs "$$RUNS" \
		$(if $(MODEL),--model "$$MODEL") $(if $(LIMIT),--limit "$$LIMIT") $(if $(ONLY),--only "$$ONLY") \
		$(if $(CONTEXT_OFF),--context-off "$$CONTEXT_OFF") --drafts "$$DRAFTS" $(if $(NAME),--name "$$NAME")

eval-compare: ## Compare recorded eval runs (A=<run> B=<run>, or two or more: NAMES=<run>,<run>,..)
	@PYTHONPATH=packages $(UV) run --frozen python -m evals.report $(DEPLOYMENT_DIR) "$$A" "$$B" "$$NAMES"

test: lint ## Lint, check the README table and run the tests on the connected lake (never builds one)
	$(UV) run --frozen python scripts/update_readme_packages.py --check
	$(UV) run --frozen pytest -q --durations=10
	@$(MAKE) --no-print-directory references-check

.PHONY: test-fast
test-fast: lint ## The same without the tests that need a lake, in seconds, for while you work
	$(UV) run --frozen python scripts/update_readme_packages.py --check
	$(UV) run --frozen pytest -q tests

lint: evals-check ## Check the eval files, the Markdown links, and Python lint rules and formatting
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

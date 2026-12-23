# Repository-owned implementation of the make-v2 execution phases.
#
# The root Makefile is Core's generated make-v2 facade (do not edit it); it
# includes this file and routes each phase to one repo-* leaf below.
#
# CI parity:
#   setup     -> the locked `uv sync --locked --no-build` every workflow runs
#   validate  -> the package and its shipped contracts load; MANIFEST.md lists
#                exactly the tracked files
#   check     -> ruff check and ruff format --check over src/, the scope
#                l9-lint-test.yml lints (SOURCE_DIR)
#   test-fast -> the bounded selection a pull request runs (l9-lint-test.yml,
#                pr-checks.yml and Core's repository verification)
#   test      -> the whole pytest suite, run by deep-plan.yml on an apply
#
# Core runs each phase as its own make process with its inherited configuration
# (ruff.toml, pytest.ini, uv.toml, requirements-ci.txt, ...) materialized into
# the workspace, so every recipe resolves the environment it needs rather than
# relying on state a previous phase exported. requirements-ci.txt carries
# Core's toolchain lock (uv, ruff, mypy, pytest, ...); it is installed when
# present (Core CI) and is absent from a plain checkout, where an existing uv is
# used.
#
# Executed-version alignment: the phases run ruff, mypy and pytest from .venv,
# which `uv sync` builds from uv.lock, and uv.lock may resolve a different
# version than Core's lock. So, when requirements-ci.txt is present, setup then
# installs exactly those three tools into .venv constrained by it (`-c`): Core's
# pin wins in the environment the checks use, the product's own dependency
# constraints in pyproject.toml are untouched, and a Core lock bump needs no
# change here. A requirements-ci.txt that stops pinning one of them fails setup
# rather than installing it unpinned. Setup prints the executed versions.
#
# The project has no build system, so uv does not install pr_repair into the
# environment; Core's pytest.ini has no `pythonpath`, so the test recipes put
# src/ on PYTHONPATH themselves (pyproject's `pythonpath = ["src"]` is ignored
# once pytest.ini exists).
PYTHON ?= python3
VENV := $(CURDIR)/.venv
BIN := $(VENV)/bin
CI_TOOLS := ruff mypy pytest
export PYTHONDONTWRITEBYTECODE := 1

.PHONY: repo-setup repo-validate repo-check repo-test-fast repo-test
.PHONY: pr-fix pr-fix-dry pr-fix-propose pr-fix-verify pr-fix-learn

repo-setup: ## Install the pinned uv (when Core provides it), sync the locked environment, align the CI tools to Core's lock
	@if [ -f requirements-ci.txt ]; then \
		"$(PYTHON)" -m pip install --quiet --only-binary :all: -r requirements-ci.txt; \
	fi
	@if "$(PYTHON)" -m uv --version >/dev/null 2>&1; then \
		"$(PYTHON)" -m uv sync --locked --no-build; \
	else \
		uv sync --locked --no-build; \
	fi
	@if [ -f requirements-ci.txt ]; then \
		for tool in $(CI_TOOLS); do \
			grep -Eq "^$$tool==" requirements-ci.txt \
				|| { echo "requirements-ci.txt does not pin $$tool" >&2; exit 1; }; \
		done; \
		"$(PYTHON)" -m uv pip install --quiet --only-binary :all: \
			--python "$(BIN)/python" -c requirements-ci.txt $(CI_TOOLS); \
	fi
	@echo "executed CI tool versions ($(BIN)):"
	@"$(BIN)/ruff" --version
	@"$(BIN)/mypy" --version
	@"$(BIN)/python" -B -c "import pytest; print('pytest', pytest.__version__)"

repo-validate: ## The package imports, its shipped contracts parse and MANIFEST.md is current
	@PYTHONPATH=src "$(BIN)/python" -B -c "import pr_repair.cli"
	@"$(BIN)/python" -B -c "import json, pathlib; json.loads(pathlib.Path('contracts/agent-review-payload.schema.json').read_text(encoding='utf-8'))"
	@"$(BIN)/python" -B -c "import pathlib, yaml; yaml.safe_load(pathlib.Path('contracts/fix_matrix.yaml').read_text(encoding='utf-8'))"
	@"$(BIN)/python" -B scripts/check_manifest.py

repo-check: ## Ruff lint and format check over src/
	@"$(BIN)/ruff" --version
	@"$(BIN)/ruff" check src
	@"$(BIN)/ruff" format --check src

repo-test-fast: ## Bounded pull-request test selection
	@"$(BIN)/python" -B -c "import pytest; print('pytest', pytest.__version__)"
	@PYTHONPATH=src "$(BIN)/pytest" -q -p no:cacheprovider tests/unit tests/security tests/compliance

repo-test: ## Whole pytest suite
	@"$(BIN)/python" -B -c "import pytest; print('pytest', pytest.__version__)"
	@PYTHONPATH=src "$(BIN)/pytest" -q -p no:cacheprovider

# Operator entry points for the PR repair CLI (unchanged from the previous
# root Makefile; tests/unit/test_makefile_contract.py binds them to the CLI).
pr-fix:
	python -m pr_repair.cli run --mode repair_and_verify

pr-fix-dry:
	python -m pr_repair.cli run --mode dry_run

pr-fix-propose:
	python -m pr_repair.cli run --mode propose_only

pr-fix-verify:
	python -m pr_repair.cli verify

pr-fix-learn:
	python -m pr_repair.cli learn

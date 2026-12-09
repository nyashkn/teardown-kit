set shell := ["bash", "-euo", "pipefail", "-c"]
run := "uv run"

default:
    @just --list --unsorted

setup:
    uv sync

lint:
    {{ run }} ruff format --check .
    {{ run }} ruff check .

imports:
    {{ run }} lint-imports

test:
    {{ run }} pytest -q

# known-vulnerability scan of the locked dependencies (what the daily audit workflow runs)
audit:
    uv export --frozen --no-hashes --no-emit-project -o /tmp/teardown-kit-audit.txt
    uvx pip-audit -r /tmp/teardown-kit-audit.txt --no-deps --disable-pip

# static audit of the workflows
workflows:
    uvx zizmor .github

# every gate
ci: lint imports test

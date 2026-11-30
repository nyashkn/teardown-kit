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

# every gate
ci: lint imports test

.PHONY: check lint types test invariants e2e replicate

check: lint types test invariants e2e replicate

lint:
	uv run ruff check src tests

types:
	uv run mypy --strict src

test:
	uv run pytest tests/unit tests/integration -q

invariants:
	uv run pytest tests/invariants -q

e2e:
	uv run pytest tests/e2e -q

replicate:
	uv run pytest tests/replicate -q

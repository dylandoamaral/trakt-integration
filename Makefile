.PHONY: setup format check test homeassistant

setup:
	scripts/setup

format:
	uv run ruff format
	uv run ruff check --fix

check:
	uv run ruff format --check
	uv run ruff check
	uv run mypy

test:
	uv run pytest

homeassistant:
	uv run hass --config config

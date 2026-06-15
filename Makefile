.PHONY: help install test lint format typecheck run

VENV_PYTHON := .venv/Scripts/python

help:
	@echo "Available targets:"
	@echo "  install    - install production dependencies"
	@echo "  install-dev - install development dependencies"
	@echo "  test       - run pytest"
	@echo "  lint       - run ruff linter"
	@echo "  format     - run ruff formatter"
	@echo "  typecheck  - run mypy"
	@echo "  run        - start uvicorn dev server"

install:
	$(VENV_PYTHON) -m pip install -r requirements.txt

install-dev:
	$(VENV_PYTHON) -m pip install -r requirements.txt
	$(VENV_PYTHON) -m pip install pytest pytest-asyncio httpx ruff mypy

test:
	$(VENV_PYTHON) -m pytest tests/ -v

lint:
	$(VENV_PYTHON) -m ruff check app/ tests/

format:
	$(VENV_PYTHON) -m ruff format app/ tests/

typecheck:
	$(VENV_PYTHON) -m mypy app/ --ignore-missing-imports

run:
	$(VENV_PYTHON) -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

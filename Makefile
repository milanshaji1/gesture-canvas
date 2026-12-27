.PHONY: setup demo test eval try render

PYTHON ?= python3
PY := .venv/bin/python
TEXT ?= make it blue and slow

setup:
	@$(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { \
		echo "This needs Python 3.11 or later, and $(PYTHON) is $$($(PYTHON) -V)."; \
		echo "Name a newer one like this: make setup PYTHON=python3.12"; \
		exit 1; }
	$(PYTHON) -m venv .venv
	.venv/bin/pip install -q -e ".[dev]"

demo:
	@$(PY) -m scenedirector.demo

test:
	$(PY) -m pytest

eval:
	$(PY) eval/run_eval.py

try:
	$(PY) -m scenedirector.cli "$(TEXT)"

render:
	$(PYTHON) td/render_test.py

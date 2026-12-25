.PHONY: setup demo test eval try

PY := .venv/bin/python
TEXT ?= make it blue and slow

setup:
	python3 -m venv .venv
	.venv/bin/pip install -q -e ".[dev]"

demo:
	@$(PY) -m scenedirector.demo

test:
	$(PY) -m pytest

eval:
	$(PY) eval/run_eval.py

try:
	$(PY) -m scenedirector.cli "$(TEXT)"

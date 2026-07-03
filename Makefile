.PHONY: install verify

install:
	uv sync

verify:
	uv run verify.py

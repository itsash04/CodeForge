.PHONY: install dev run check sandbox demo clean

install:
	python -m pip install -e .

dev:
	python -m pip install -e ".[dev]"

run:
	python -m codeforge

check:
	ruff check codeforge tests evaluation
	python -m pytest -q

sandbox:
	docker build -f docker/sandbox.Dockerfile -t codeforge-sandbox:py311 .

demo:
	python -m codeforge

clean:
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info

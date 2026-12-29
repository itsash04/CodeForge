#!/usr/bin/env bash
set -euo pipefail

ruff check codeforge tests evaluation
python -m pytest -q

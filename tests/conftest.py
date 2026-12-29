from __future__ import annotations

import difflib
from pathlib import Path

import pytest

from codeforge.config import Settings


@pytest.fixture

def project(tmp_path: Path) -> Path:
    root = tmp_path / "sample-project"
    root.mkdir()
    (root / "pricing.py").write_text(
        'def calculate_discount(price: float, percent: float) -> float:\n'
        '    return price - percent\n',
        encoding="utf-8",
    )
    (root / "tests").mkdir()
    (root / "tests" / "test_pricing.py").write_text(
        "from pricing import calculate_discount\n\n"
        "def test_discount():\n"
        "    assert calculate_discount(100, 20) == 80\n",
        encoding="utf-8",
    )
    return root


@pytest.fixture

def settings(tmp_path: Path, project: Path) -> Settings:
    return Settings(
        allowed_roots=(project.parent,),
        home=tmp_path / "codeforge-home",
        max_repair_attempts=3,
    )


def make_patch(root: Path, relative: str, updated: str) -> str:
    original = (root / relative).read_text(encoding="utf-8").splitlines(keepends=True)
    replacement = updated.splitlines(keepends=True)
    diff = difflib.unified_diff(
        original,
        replacement,
        fromfile=f"a/{relative}",
        tofile=f"b/{relative}",
        n=3,
    )
    return "".join(diff)

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codeforge.agent import build_repair_prompt, collect_context
from codeforge.ollama import (
    ModelError,
    _extract_workspace_snapshot,
    _parse_file_updates,
    _updates_to_patch,
)
from codeforge.patching import apply_patch


def test_collect_context_is_exact_json_snapshot(project: Path) -> None:
    context = collect_context(project, max_files=20, max_chars=10_000)
    snapshot = json.loads(context)

    assert snapshot["pricing.py"] == (project / "pricing.py").read_text(encoding="utf-8")
    assert snapshot["tests/test_pricing.py"] == (
        project / "tests/test_pricing.py"
    ).read_text(encoding="utf-8")


def test_repair_prompt_has_parseable_workspace_snapshot(project: Path) -> None:
    prompt = build_repair_prompt(
        {
            "objective": "Fix the discount calculation.",
            "context": collect_context(project, max_files=20, max_chars=10_000),
        }
    )

    snapshot = _extract_workspace_snapshot(prompt)
    assert "pricing.py" in snapshot
    assert "tests/test_pricing.py" in snapshot
    assert '"files"' in prompt


def test_structured_file_update_builds_applicable_patch(project: Path) -> None:
    originals = {
        "pricing.py": (project / "pricing.py").read_text(encoding="utf-8"),
    }
    response = json.dumps(
        {
            "files": [
                {
                    "path": "pricing.py",
                    "content": (
                        "def calculate_discount(price: float, percent: float) -> float:\n"
                        "    if price < 0 or not 0 <= percent <= 100:\n"
                        "        raise ValueError('invalid price or discount')\n"
                        "    return price * (1 - percent / 100)\n"
                    ),
                }
            ]
        }
    )
    updates = _parse_file_updates(response)
    patch = _updates_to_patch(originals, updates)

    changed = apply_patch(project, patch)

    assert changed == ("pricing.py",)
    updated = (project / "pricing.py").read_text(encoding="utf-8")
    assert "percent / 100" in updated
    assert "raise ValueError" in updated


def test_file_update_rejects_path_traversal() -> None:
    response = json.dumps({"files": [{"path": "../outside.py", "content": "bad\n"}]})
    with pytest.raises(ModelError, match="unsafe relative path"):
        _parse_file_updates(response)


def test_file_update_rejects_duplicate_paths() -> None:
    response = json.dumps(
        {
            "files": [
                {"path": "pricing.py", "content": "one\n"},
                {"path": "pricing.py", "content": "two\n"},
            ]
        }
    )
    with pytest.raises(ModelError, match="duplicate"):
        _parse_file_updates(response)


def test_file_update_rejects_non_json_diff_response() -> None:
    with pytest.raises(ModelError, match="required JSON"):
        _parse_file_updates("--- a/pricing.py\n+++ b/pricing.py\n")


def test_ollama_client_requests_schema_and_returns_generated_diff(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from codeforge import ollama as ollama_module
    from codeforge.ollama import OllamaClient

    updated_content = (
        "def calculate_discount(price: float, percent: float) -> float:\n"
        "    return price * (1 - percent / 100)\n"
    )
    response_content = json.dumps(
        {"files": [{"path": "pricing.py", "content": updated_content}]}
    )

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"message": {"content": response_content}}

    class FakeClient:
        def __init__(self, timeout: float) -> None:
            assert timeout == 240.0

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def post(self, url: str, json: dict[str, object]) -> FakeResponse:
            assert url == "http://127.0.0.1:11434/api/chat"
            assert json["format"]["required"] == ["files"]
            assert json["options"]["temperature"] == 0.0
            return FakeResponse()

    monkeypatch.setattr(ollama_module.httpx, "Client", FakeClient)
    prompt = build_repair_prompt(
        {
            "objective": "Fix the discount calculation.",
            "context": collect_context(project, max_files=20, max_chars=10_000),
        }
    )

    patch = OllamaClient().generate_patch(prompt)
    apply_patch(project, patch)

    assert "percent / 100" in (project / "pricing.py").read_text(encoding="utf-8")


def test_structured_two_file_update_creates_one_reviewable_patch(project: Path) -> None:
    originals = {
        "pricing.py": (project / "pricing.py").read_text(encoding="utf-8"),
        "tests/test_pricing.py": (project / "tests/test_pricing.py").read_text(encoding="utf-8"),
    }
    updates = [
        {
            "path": "pricing.py",
            "content": (
                "def calculate_discount(price: float, percent: float) -> float:\\n"
                "    if price < 0 or not 0 <= percent <= 100:\\n"
                "        raise ValueError('invalid')\\n"
                "    return price * (1 - percent / 100)\\n"
            ).replace("\\\\n", "\\n"),
        },
        {
            "path": "tests/test_pricing.py",
            "content": originals["tests/test_pricing.py"] + "\\n\\ndef test_new_regression_case() -> None:\\n    assert True\\n".replace("\\\\n", "\\n"),
        },
    ]
    patch = _updates_to_patch(originals, updates)

    changed = apply_patch(project, patch)

    assert changed == ("pricing.py", "tests/test_pricing.py")
    assert "percent / 100" in (project / "pricing.py").read_text(encoding="utf-8")
    assert "test_new_regression_case" in (
        project / "tests/test_pricing.py"
    ).read_text(encoding="utf-8")

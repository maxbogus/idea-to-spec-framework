"""Mandatory quality-gates прогона: семантика «na = fail» (ATOM-5.4).

Проверяются: схема/дефолтная политика, override по id, измерение гейтов и
главное правило — у обязательного гейта статус `na` (измерения нет) это
провал; необязательный гейт на вердикт не влияет.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec.quality_gates import (
    DEFAULT_QUALITY_GATES,
    GATE_TYPES,
    evaluate_quality_gates,
    load_policy,
    validate_policy,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = REPO_ROOT / "templates" / "quality-gates.schema.json"


def _policy(*gates: dict[str, Any]) -> dict[str, Any]:
    """Политика из перечисленных гейтов."""
    return {"version": 1, "gates": list(gates)}


def _run_dir(tmp_path: Path, files: tuple[str, ...] = ("brief.md", "spec.md")) -> Path:
    """Каталог прогона с указанными артефактами."""
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    for name in files:
        (run / name).write_text("x", encoding="utf-8")
    return run


def test_default_policy_is_valid() -> None:
    """Дефолтная политика проходит validate_policy."""
    assert validate_policy(DEFAULT_QUALITY_GATES) == []


def test_schema_types_match_module() -> None:
    """Типы гейтов в JSON-схеме совпадают с GATE_TYPES модуля."""
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    enum = schema["properties"]["gates"]["items"]["properties"]["type"]["enum"]
    assert set(enum) == GATE_TYPES


def test_validate_policy_rejects_unknown_type() -> None:
    """Неизвестный тип гейта — проблема."""
    problems = validate_policy(_policy({"id": "g1", "type": "package-present"}))
    assert any("неизвестный тип" in item for item in problems)


def test_validate_policy_requires_fields_by_type() -> None:
    """artifact-present без path, metric без metric, limit без max — проблемы."""
    assert any(
        "без path" in p for p in validate_policy(_policy({"id": "a", "type": "artifact-present"}))
    )
    assert any("без metric" in p for p in validate_policy(_policy({"id": "m", "type": "metric"})))
    limit = {"id": "l", "type": "limit", "metric": "x"}
    assert any("без max" in p for p in validate_policy(_policy(limit)))


def test_validate_policy_rejects_duplicate_ids() -> None:
    """Повтор id гейта — проблема."""
    dup = _policy(
        {"id": "same", "type": "artifact-present", "path": "a.md"},
        {"id": "same", "type": "artifact-present", "path": "b.md"},
    )
    assert any("повторяется" in item for item in validate_policy(dup))


def test_override_merges_by_id(tmp_path: Path) -> None:
    """Override из <run>/quality-gates.json заменяет дефолтный гейт по id."""
    run = _run_dir(tmp_path)
    override = _policy(
        {"id": "artifact-brief", "type": "artifact-present", "path": "brief.md", "mandatory": False},
        {"id": "artifact-cjm", "type": "artifact-present", "path": "cjm.md"},
    )
    (run / "quality-gates.json").write_text(json.dumps(override), encoding="utf-8")

    policy = load_policy(run)
    by_id = {gate["id"]: gate for gate in policy["gates"]}
    assert by_id["artifact-brief"]["mandatory"] is False
    assert "artifact-cjm" in by_id
    assert "artifact-spec" in by_id


def test_invalid_override_raises(tmp_path: Path) -> None:
    """Невалидный override — ValueError, а не тихий пропуск."""
    run = _run_dir(tmp_path)
    wrong = {"version": 1, "gates": [{"id": "x", "type": "nope"}]}
    (run / "quality-gates.json").write_text(json.dumps(wrong), encoding="utf-8")
    with pytest.raises(ValueError):
        load_policy(run)


def test_artifact_present_pass_and_fail(tmp_path: Path) -> None:
    """artifact-present: файл есть — pass, нет — fail."""
    run = _run_dir(tmp_path, ("brief.md",))
    policy = _policy(
        {"id": "a-brief", "type": "artifact-present", "path": "brief.md"},
        {"id": "a-spec", "type": "artifact-present", "path": "spec.md"},
    )
    result = evaluate_quality_gates(policy, run)
    assert [item["status"] for item in result["results"]] == ["pass", "fail"]
    assert result["failed"] == ["a-spec"]
    assert result["verdict"] == "fail"


def test_mandatory_na_is_fail(tmp_path: Path) -> None:
    """Главное правило: mandatory-гейт со статусом na — провал."""
    run = _run_dir(tmp_path)
    policy = _policy({"id": "metric-coverage", "type": "metric", "metric": "coverage"})
    result = evaluate_quality_gates(policy, run, metrics={})
    assert result["results"][0]["status"] == "na"
    assert result["results"][0]["passed"] is False
    assert result["failed"] == ["metric-coverage"]
    assert result["verdict"] == "fail"


def test_non_mandatory_na_does_not_fail_verdict(tmp_path: Path) -> None:
    """Необязательный гейт со статусом na на вердикт не влияет."""
    run = _run_dir(tmp_path)
    policy = _policy({"id": "metric-opt", "type": "metric", "metric": "x", "mandatory": False})
    result = evaluate_quality_gates(policy, run, metrics={})
    assert result["results"][0]["status"] == "na"
    assert result["failed"] == []
    assert result["verdict"] == "pass"


def test_limit_gate_pass_fail_and_na(tmp_path: Path) -> None:
    """limit: метрика ≤ max — pass, > max — fail, нет метрики — na."""
    run = _run_dir(tmp_path)
    gate = {"id": "limit-cov", "type": "limit", "metric": "coverage", "max": 0.5}
    ok = evaluate_quality_gates(_policy(gate), run, metrics={"coverage": 0.4})
    assert ok["verdict"] == "pass"
    over = evaluate_quality_gates(_policy(gate), run, metrics={"coverage": 0.9})
    assert over["verdict"] == "fail"
    na = evaluate_quality_gates(_policy(gate), run, metrics={})
    assert na["results"][0]["status"] == "na"
    assert na["verdict"] == "fail"


def test_default_policy_on_reference_run() -> None:
    """На эталонном прогоне auto-001 дефолтная политика — pass."""
    run = REPO_ROOT / "output" / "auto-001"
    result = evaluate_quality_gates(load_policy(run), run)
    assert result["verdict"] == "pass"

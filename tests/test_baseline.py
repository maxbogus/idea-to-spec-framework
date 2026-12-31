"""Baseline-diff проваленных кейсов: new / known / resolved (ATOM-5.1).

Порт приёма atom-frontend-audit-agent: набор известных провалов
(baseline.json) сравнивается с провалами нового отчёта; идентификатор —
id кейса, поэтому перестановка строк в отчёте не превращает known в new.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec.baseline import (
    BASELINE_VERSION,
    build_baseline,
    diff_against_baseline,
    load_baseline,
    save_baseline,
)
from summarize_eval import summarize

REPO_ROOT = Path(__file__).resolve().parent.parent


def _report(tmp_path: Path, results: list[tuple[str, bool]]) -> Path:
    """Записать минимальный отчёт promptfoo: (id кейса, success).

    Args:
        tmp_path: Каталог для временных файлов.
        results: Пары «id кейса → прошёл ли».

    Returns:
        Путь к записанному отчёту.
    """
    items: list[dict[str, Any]] = []
    for case_id, ok in results:
        contract = {
            "id": case_id,
            "scenario": case_id.split("-")[0],
            "role": "orchestrator",
            "mode": "auto",
            "must_contain": [],
            "must_not_contain": [],
        }
        items.append(
            {
                "vars": {
                    "id": case_id,
                    "scenario": contract["scenario"],
                    "contract": json.dumps(contract, ensure_ascii=False),
                },
                "response": {"output": "ok"},
                "success": ok,
            }
        )
    path = tmp_path / "eval.json"
    path.write_text(
        json.dumps({"results": {"results": items}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def test_diff_classifies_new_known_resolved() -> None:
    """Провал вне baseline — new, известный — known, ушедший — resolved."""
    diff = diff_against_baseline(
        current_failed=["CRIT-02-detects-uncovered-business-requirement", "NEW-01-regression"],
        baseline_ids=["CRIT-02-detects-uncovered-business-requirement", "OLD-01-fixed"],
    )
    assert diff["new"] == ["NEW-01-regression"]
    assert diff["known"] == ["CRIT-02-detects-uncovered-business-requirement"]
    assert diff["resolved"] == ["OLD-01-fixed"]


def test_diff_is_set_based_and_sorted() -> None:
    """Порядок и дубликаты не влияют: сравнение по множеству, вывод отсортирован."""
    diff = diff_against_baseline(current_failed=["B", "A", "A"], baseline_ids=["C", "A", "C"])
    assert diff == {"new": ["B"], "known": ["A"], "resolved": ["C"]}


def test_build_baseline_dedupes_and_sorts() -> None:
    """Baseline хранит уникальные id по порядку."""
    assert build_baseline(["Z", "A", "A"]) == {"version": BASELINE_VERSION, "ids": ["A", "Z"]}


def test_load_baseline_missing_file_is_empty(tmp_path: Path) -> None:
    """Отсутствующий baseline — пустой набор, а не ошибка."""
    assert load_baseline(tmp_path / "nope.json") == {"version": BASELINE_VERSION, "ids": []}


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    """Сохранённый baseline читается обратно без потерь."""
    path = tmp_path / "nested" / "baseline.json"
    saved = save_baseline(path, ["B", "A", "A"])
    assert saved["ids"] == ["A", "B"]
    assert load_baseline(path) == saved
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == BASELINE_VERSION


def test_load_baseline_rejects_bad_structure(tmp_path: Path) -> None:
    """Файл без списка ids — ошибка, а не тихий пустой baseline."""
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"version": 1, "ids": "not-a-list"}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_baseline(path)


def test_summarize_without_baseline_has_no_diff(tmp_path: Path) -> None:
    """Без baseline_diff ключ не появляется."""
    report = _report(tmp_path, [("C1-a", False)])
    assert "baseline_diff" not in summarize(report)


def test_summarize_with_baseline_produces_diff(tmp_path: Path) -> None:
    """summarize(..., baseline_path=...) добавляет new/known/resolved."""
    report = _report(
        tmp_path,
        [("CRIT-02-x", False), ("NEW-01-y", False), ("SA-04-z", True)],
    )
    baseline = tmp_path / "baseline.json"
    save_baseline(baseline, ["CRIT-02-x", "SA-04-z"])

    diff = summarize(report, baseline_path=baseline)["baseline_diff"]
    assert diff["new"] == ["NEW-01-y"]
    assert diff["known"] == ["CRIT-02-x"]
    assert diff["resolved"] == ["SA-04-z"]


def test_cli_baseline_and_write_baseline(tmp_path: Path) -> None:
    """CLI: --baseline даёт diff, --write-baseline фиксирует текущие провалы."""
    report = _report(tmp_path, [("A-1", False), ("B-2", True)])
    baseline = tmp_path / "baseline.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "summarize_eval.py"),
            str(report),
            "--json",
            "--baseline",
            str(baseline),
            "--write-baseline",
            str(baseline),
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    payload = json.loads(completed.stdout)
    assert payload["ok"] is True
    assert payload["details"]["baseline_diff"]["new"] == ["A-1"]
    assert load_baseline(baseline)["ids"] == ["A-1"]

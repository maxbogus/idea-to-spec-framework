"""Проверки сводки метрик eval (`scripts/summarize_eval.py`).

Метрики ловят типовые ошибки промптов: непомеченное изобретённое утверждение,
нарушение границ ролей (BA пишет use cases), нарушение режима (auto задаёт
вопросы; chat игнорирует три блока вопроса).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec.paths import EVAL_CASES_FILE
from summarize_eval import compare_reports, summarize

REPO_ROOT = Path(__file__).resolve().parent.parent


def _case(case_id: str) -> dict[str, Any]:
    """Найти контракт кейса по идентификатору.

    Args:
        case_id: Идентификатор кейса.

    Returns:
        Контракт кейса.

    Raises:
        AssertionError: Если кейс не найден.
    """
    for line in EVAL_CASES_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        contract = json.loads(json.loads(line)["vars"]["contract"])
        if contract["id"] == case_id:
            return dict(contract)
    raise AssertionError(f"Кейс {case_id} не найден")


def _result(case: dict[str, Any], output: str, success: bool) -> dict[str, Any]:
    """Собрать элемент отчёта promptfoo для одного кейса.

    Args:
        case: Контракт кейса.
        output: Текст ответа модели.
        success: Признак успеха кейса.

    Returns:
        Словарь в формате отчёта promptfoo.
    """
    return {
        "vars": {
            "id": case["id"],
            "scenario": case["scenario"],
            "contract": json.dumps(case, ensure_ascii=False),
        },
        "response": {"output": output},
        "success": success,
    }


def _write_report(tmp_path: Path, results: list[dict[str, Any]]) -> Path:
    """Записать отчёт promptfoo во временный файл.

    Args:
        tmp_path: Каталог для временных файлов.
        results: Элементы отчёта.

    Returns:
        Путь к записанному отчёту.
    """
    report = tmp_path / "eval.json"
    report.write_text(
        json.dumps({"results": {"results": results}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return report


def test_pass_rate_counts(tmp_path: Path) -> None:
    """Pass rate считается по всем результатам отчёта."""
    pm = _case("PM-01-measurable-metric-vague-idea")
    orch = _case("ORCH-01-auto-no-questions")
    report = _write_report(tmp_path, [_result(pm, "ok", True), _result(orch, "bad", False)])

    summary = summarize(report)
    assert summary["total"] == 2
    assert summary["passed"] == 1
    assert summary["pass_rate"] == 0.5


def test_fact_discipline_counts(tmp_path: Path) -> None:
    """Кейс, требующий маркера допущения, засчитывается только с маркером."""
    ba = _case("BA-02-fact-vs-assumption")
    marked = _write_report(tmp_path, [_result(ba, "10 млн пользователей — допущение", True)])
    assert summarize(marked)["fact_discipline"]["marked"] == 1

    unmarked = tmp_path / "unmarked"
    unmarked.mkdir()
    plain = _write_report(unmarked, [_result(ba, "10 млн пользователей", True)])
    summary = summarize(plain)
    assert summary["fact_discipline"]["required_cases"] == 1
    assert summary["fact_discipline"]["marked"] == 0


def test_boundary_violation_detected(tmp_path: Path) -> None:
    """BA-ответ с use cases (UC-) фиксируется как нарушение границы ролей."""
    ba = _case("BA-01-personas-jtbd")
    report = _write_report(tmp_path, [_result(ba, "UC-1 FR-1", False)])

    summary = summarize(report)
    assert "BA-01-personas-jtbd" in summary["boundary_violations"]


def test_mode_violation_detected(tmp_path: Path) -> None:
    """Chat-ответ без трёх блоков вопроса фиксируется как нарушение режима."""
    orch = _case("ORCH-02-chat-three-block-questions")
    report = _write_report(tmp_path, [_result(orch, "Вопрос: какой контур?", False)])

    summary = summarize(report)
    assert "ORCH-02-chat-three-block-questions" in summary["mode_violations"]


def test_auto_question_is_mode_violation(tmp_path: Path) -> None:
    """Вопрос в режиме auto фиксируется как нарушение режима."""
    orch = _case("ORCH-01-auto-no-questions")
    report = _write_report(
        tmp_path,
        [_result(orch, "Зачем я это спрашиваю: чтобы понять контур", False)],
    )

    summary = summarize(report)
    assert "ORCH-01-auto-no-questions" in summary["mode_violations"]


def test_summary_requires_results(tmp_path: Path) -> None:
    """Пустой отчёт — ошибка разбора, а не нулевые метрики."""
    report = tmp_path / "empty.json"
    report.write_text(json.dumps({"results": {"results": []}}), encoding="utf-8")
    with pytest.raises(ValueError):
        summarize(report)


def _synth_result(
    case_id: str,
    output: str,
    success: bool,
    *,
    scenario: str = "SYN",
    must_contain: list[str] | None = None,
    must_not_contain: list[str] | None = None,
) -> dict[str, Any]:
    """Собрать результат отчёта с заданным контрактом must_contain/must_not_contain."""
    contract = {
        "id": case_id,
        "scenario": scenario,
        "must_contain": must_contain or [],
        "must_not_contain": must_not_contain or [],
    }
    return {
        "vars": {
            "id": case_id,
            "scenario": scenario,
            "contract": json.dumps(contract, ensure_ascii=False),
        },
        "response": {"output": output},
        "success": success,
    }


def test_item_metrics_precision_recall_f1(tmp_path: Path) -> None:
    """Попадание в контракт как IR-классификация: TP/FP/FN/TN → P/R/F1."""
    results = [
        _synth_result("C1", "A B", True, must_contain=["A", "B"], must_not_contain=["X"]),
        _synth_result("C2", "A X", False, must_contain=["A", "B"], must_not_contain=["X"]),
    ]
    summary = summarize(_write_report(tmp_path, results))
    assert summary["item_counts"] == {"tp": 3, "fp": 1, "fn": 1, "tn": 1}
    assert summary["precision"] == pytest.approx(0.75)
    assert summary["recall"] == pytest.approx(0.75)
    assert summary["f1"] == pytest.approx(0.75)


def test_pr_auc_is_bounded(tmp_path: Path) -> None:
    """PR-AUC-прокси по доле выполненных пунктов контракта лежит в [0, 1]."""
    results = [
        _synth_result("C1", "A B", True, must_contain=["A", "B"], must_not_contain=["X"]),
        _synth_result("C2", "X", False, must_contain=["A"], must_not_contain=["X"]),
    ]
    summary = summarize(_write_report(tmp_path, results))
    assert 0.0 <= summary["pr_auc"] <= 1.0


def test_json_flag_emits_machine_envelope(tmp_path: Path) -> None:
    """`--json` отдаёт конверт `{schema_version, ok, problems, details}`."""
    report = _write_report(tmp_path, [_synth_result("C1", "A", True, must_contain=["A"])])
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "summarize_eval.py"), str(report), "--json"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    payload = json.loads(completed.stdout)
    assert payload["schema_version"] == "1"
    assert payload["ok"] is True
    assert payload["details"]["total"] == 1


def test_compare_reports_psi_and_regression(tmp_path: Path) -> None:
    """Сравнение двух прогонов: PSI ≥ 0 и roll_rate = доля регрессий."""
    base_dir = tmp_path / "base"
    cur_dir = tmp_path / "cur"
    base_dir.mkdir()
    cur_dir.mkdir()
    baseline = _write_report(
        base_dir,
        [
            _synth_result("C1", "A B", True, must_contain=["A", "B"]),
            _synth_result("C2", "A B", True, must_contain=["A", "B"]),
        ],
    )
    current = _write_report(
        cur_dir,
        [
            _synth_result("C1", "A B", True, must_contain=["A", "B"]),
            _synth_result("C2", "", False, must_contain=["A", "B"]),
        ],
    )
    result = compare_reports(baseline, current)
    assert result["psi"] >= 0.0
    assert result["regression"]["regressed"] == 1
    assert result["regression"]["roll_rate"] == pytest.approx(0.5)

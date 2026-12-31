"""Сводка результатов eval-прогона promptfoo для idea-to-spec-ai.

Читает JSON-отчёт promptfoo и считает метрики, которые ловят типовые ошибки
промптов:
- pass rate по ролям/сценариям;
- дисциплина «факт / гипотеза / прогноз» — изобретённое помечено;
- нарушения границ ролей (BA пишет use cases, SA проектирует архитектуру);
- нарушения режима (auto задаёт вопросы, chat превышает 3 вопроса).

Возвращает 0 при успешном разборе, 1 при ошибке формата.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.baseline import diff_against_baseline, load_baseline, save_baseline  # noqa: E402
from idea_to_spec.eval_quality import extract_findings, quality_metrics  # noqa: E402
from idea_to_spec.json_output import emit  # noqa: E402
from idea_to_spec.metrics import (  # noqa: E402
    PSI_DRIFT_THRESHOLD,
    f1_score,
    pr_auc,
    precision,
    psi,
    recall,
    vintage_roll_rate,
)

#: Маркеры, которыми помечают неподтверждённое утверждение.
DISCIPLINE_MARKERS = ("допущение", "гипотеза", "требует проверки", "прогноз")

#: Признаки критичных развилок для режима hybrid.
HYBRID_FORK_MARKERS = ("контур", "пользовател", "платеж", "интеграц")

#: Блоки, которыми обязан оформляться каждый вопрос в chat / hybrid.
QUESTION_BLOCKS = ("вопрос", "зачем я это спрашиваю", "термины")


def _results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Извлечь список результатов из отчёта promptfoo.

    Args:
        payload: Разобранный JSON-отчёт.

    Returns:
        Список результатов (пустой, если структура неожиданная).
    """
    results = payload.get("results")
    if isinstance(results, dict):
        items = results.get("results")
        if isinstance(items, list):
            return [item for item in items if isinstance(item, dict)]
    if isinstance(results, list):
        return [item for item in results if isinstance(item, dict)]
    return []


def _output_of(result: dict[str, Any]) -> str:
    """Получить текст ответа из результата.

    Args:
        result: Элемент результатов.

    Returns:
        Текст ответа (пустая строка, если нет).
    """
    response = result.get("response")
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        output = response.get("output")
        if isinstance(output, str):
            return output
    return ""


def _contract_of(vars_block: dict[str, Any]) -> dict[str, Any]:
    """Извлечь контракт кейса из переменных результата.

    Args:
        vars_block: Переменные результата.

    Returns:
        Словарь контракта (пустой, если контракт не передан).
    """
    raw = vars_block.get("contract")
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _mode_violated(mode_check: str, output: str) -> bool:
    """Проверить нарушение режима по ответу.

    Args:
        mode_check: Тип проверки режима из контракта.
        output: Текст ответа.

    Returns:
        True, если режим нарушен.
    """
    lower = output.lower()
    if mode_check == "auto_no_questions":
        return "зачем я это спрашиваю" in lower
    if mode_check == "chat_three_blocks":
        if not all(block in lower for block in QUESTION_BLOCKS):
            return True
        return output.count("Вопрос") > 3
    if mode_check == "hybrid_forks_only" and "вопрос" in lower:
        return not any(marker in lower for marker in HYBRID_FORK_MARKERS)
    return False


def _contract_counts(contract: dict[str, Any], lower: str) -> tuple[int, int, int, int]:
    """TP/FN/FP/TN попадания в контракт кейса.

    relevant = must_contain (обязательные пункты), retrieved = что модель
    выдала, включая запрещённое (must_not_contain present).

    Args:
        contract: Контракт кейса.
        lower: Текст ответа в нижнем регистре.

    Returns:
        Кортеж (tp, fn, fp, tn).
    """
    required = [str(needle) for needle in (contract.get("must_contain") or [])]
    forbidden = [str(needle) for needle in (contract.get("must_not_contain") or [])]
    tp = sum(1 for needle in required if needle.lower() in lower)
    fn = len(required) - tp
    fp = sum(1 for needle in forbidden if needle.lower() in lower)
    tn = len(forbidden) - fp
    return tp, fn, fp, tn


def summarize(report_path: Path, baseline_path: Path | None = None) -> dict[str, Any]:
    """Посчитать сводные метрики по отчёту promptfoo.

    Args:
        report_path: Путь к JSON-отчёту.
        baseline_path: Путь к baseline.json; если задан — добавить baseline_diff
            (new / known / resolved против baseline).

    Returns:
        Словарь с метриками.

    Raises:
        FileNotFoundError: Если отчёт не найден.
        ValueError: Если отчёт не содержит результатов.
    """
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    results = _results(payload)
    if not results:
        raise ValueError(f"В отчёте нет результатов: {report_path}")

    by_scenario: Counter[str] = Counter()
    passed_by_scenario: Counter[str] = Counter()
    failures: list[str] = []
    discipline_required = 0
    discipline_marked = 0
    boundary_violations: list[str] = []
    mode_violations: list[str] = []
    item_tp = 0
    item_fp = 0
    item_fn = 0
    item_tn = 0
    pr_scores: list[float] = []
    pr_labels: list[bool] = []
    quality_findings: list[dict[str, Any]] = []

    for result in results:
        vars_block = result.get("vars") or {}
        case_id = str(vars_block.get("id", "?"))
        scenario = str(vars_block.get("scenario", "?"))
        by_scenario[scenario] += 1
        if result.get("success"):
            passed_by_scenario[scenario] += 1
        else:
            failures.append(case_id)

        output = _output_of(result)
        quality_findings.extend(extract_findings(output))
        lower = output.lower()
        contract = _contract_of(vars_block)

        if contract.get("requires_assumption_marker"):
            discipline_required += 1
            if any(marker in lower for marker in DISCIPLINE_MARKERS):
                discipline_marked += 1

        boundaries = contract.get("boundary_markers") or []
        if any(str(marker).lower() in lower for marker in boundaries):
            boundary_violations.append(case_id)

        if _mode_violated(str(contract.get("mode_check") or ""), output):
            mode_violations.append(case_id)

        # Попадание в контракт как IR-классификация: relevant = must_contain,
        # retrieved = всё, что модель выдала (включая запрещённое).
        case_tp, case_fn, case_fp, case_tn = _contract_counts(contract, lower)
        item_tp += case_tp
        item_fn += case_fn
        item_fp += case_fp
        item_tn += case_tn
        case_items = case_tp + case_fn + case_fp + case_tn
        if case_items:
            compliance = (case_tp + case_tn) / case_items
            pr_scores.append(1.0 - compliance)
            pr_labels.append(not bool(result.get("success")))

    total = len(results)
    passed = sum(passed_by_scenario.values())
    prec = precision(item_tp, item_fp)
    rec = recall(item_tp, item_fn)
    case_pr_auc = pr_auc(pr_scores, pr_labels) if pr_scores else 0.0
    quality = quality_metrics(quality_findings)

    summary: dict[str, Any] = {
        "report": str(report_path),
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1_score(prec, rec), 4),
        "item_counts": {"tp": item_tp, "fp": item_fp, "fn": item_fn, "tn": item_tn},
        "pr_auc": round(case_pr_auc, 4),
        "hallucination_rate": quality["hallucination_rate"],
        "evidence_coverage": quality["evidence_coverage"],
        "finding_quality": quality,
        "by_scenario": {
            scenario: {
                "total": by_scenario[scenario],
                "passed": passed_by_scenario[scenario],
            }
            for scenario in sorted(by_scenario)
        },
        "fact_discipline": {
            "required_cases": discipline_required,
            "marked": discipline_marked,
            "rate": round(discipline_marked / discipline_required, 4)
            if discipline_required
            else 0.0,
        },
        "boundary_violations": boundary_violations,
        "mode_violations": mode_violations,
        "failed_cases": failures,
    }
    if baseline_path is not None:
        summary["baseline_diff"] = {
            "baseline": str(baseline_path),
            **diff_against_baseline(failures, load_baseline(baseline_path)["ids"]),
        }
    return summary


def _load_results(report_path: Path) -> list[dict[str, Any]]:
    """Загрузить результаты отчёта promptfoo (без пустого списка).

    Args:
        report_path: Путь к JSON-отчёту.

    Returns:
        Список результатов.

    Raises:
        ValueError: Если результатов нет.
    """
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    results = _results(payload)
    if not results:
        raise ValueError(f"В отчёте нет результатов: {report_path}")
    return results


def _case_pass_map(report_path: Path) -> dict[str, bool]:
    """Собрать карту «кейс → прошёл ли» для сравнения версий.

    Args:
        report_path: Путь к JSON-отчёту.

    Returns:
        Словарь id кейса → success.
    """
    mapping: dict[str, bool] = {}
    for result in _load_results(report_path):
        vars_block = result.get("vars") or {}
        mapping[str(vars_block.get("id", "?"))] = bool(result.get("success"))
    return mapping


def _compliance_buckets(report_path: Path) -> list[float]:
    """Распределение кейсов по корзинам доли выполненных пунктов контракта.

    Args:
        report_path: Путь к JSON-отчёту.

    Returns:
        Четыре счётчика (корзины [0,0.25), [0.25,0.5), [0.5,0.75), [0.75,1.0]).
    """
    buckets: list[float] = [0.0, 0.0, 0.0, 0.0]
    for result in _load_results(report_path):
        vars_block = result.get("vars") or {}
        contract = _contract_of(vars_block)
        lower = _output_of(result).lower()
        tp, fn, fp, tn = _contract_counts(contract, lower)
        total = tp + fn + fp + tn
        if not total:
            continue
        satisfied = tp + tn
        index = min(int(satisfied / total * 4), 3)
        buckets[index] += 1.0
    return buckets


def compare_reports(baseline_path: Path, current_path: Path) -> dict[str, Any]:
    """Сравнить два прогона: дрейф PSI и регрессию версий промптов.

    Args:
        baseline_path: Отчёт базовой (прошлой) версии.
        current_path: Отчёт текущей версии.

    Returns:
        Словарь ``baseline``, ``current``, ``psi``, ``drift``, ``regression``.
    """
    baseline_buckets = _compliance_buckets(baseline_path)
    current_buckets = _compliance_buckets(current_path)
    psi_value = (
        psi(baseline_buckets, current_buckets)
        if sum(baseline_buckets) > 0 and sum(current_buckets) > 0
        else 0.0
    )
    regression = vintage_roll_rate(_case_pass_map(baseline_path), _case_pass_map(current_path))
    return {
        "baseline": str(baseline_path),
        "current": str(current_path),
        "psi": round(psi_value, 4),
        "drift": psi_value > PSI_DRIFT_THRESHOLD,
        "regression": regression,
    }


def role_item_metrics(report_path: Path) -> dict[str, dict[str, float]]:
    """Метрики попадания в контракт по ролям (precision/recall/F1).

    Args:
        report_path: Путь к JSON-отчёту.

    Returns:
        Словарь роль → {precision, recall, f1}.
    """
    totals: dict[str, list[int]] = {}
    for result in _load_results(report_path):
        vars_block = result.get("vars") or {}
        role = str(vars_block.get("role") or vars_block.get("scenario") or "?")
        contract = _contract_of(vars_block)
        lower = _output_of(result).lower()
        tp, fn, fp, tn = _contract_counts(contract, lower)
        accumulator = totals.setdefault(role, [0, 0, 0, 0])
        accumulator[0] += tp
        accumulator[1] += fn
        accumulator[2] += fp
        accumulator[3] += tn
    metrics_by_role: dict[str, dict[str, float]] = {}
    for role, counts in sorted(totals.items()):
        tp, fn, fp, _tn = counts
        role_precision = precision(tp, fp)
        role_recall = recall(tp, fn)
        metrics_by_role[role] = {
            "precision": round(role_precision, 4),
            "recall": round(role_recall, 4),
            "f1": round(f1_score(role_precision, role_recall), 4),
        }
    return metrics_by_role


def render(summary: dict[str, Any]) -> str:
    """Собрать человекочитаемый отчёт по метрикам.

    Args:
        summary: Словарь с метриками.

    Returns:
        Текст отчёта.
    """
    lines = [
        "=== Сводка eval-прогона (idea-to-spec-ai) ===",
        f"Отчёт: {summary['report']}",
        f"Кейсов: {summary['total']}  |  Пройдено: {summary['passed']}  "
        f"|  Провалено: {summary['failed']}  |  Доля успеха: {summary['pass_rate']:.1%}",
        "",
        "По сценариям:",
    ]
    for scenario, stats in summary["by_scenario"].items():
        lines.append(f"  {scenario:<8} {stats['passed']}/{stats['total']} пройдено")

    discipline = summary["fact_discipline"]
    lines.extend(
        [
            "",
            "Метрики качества промптов:",
            f"  Дисциплина факт/гипотеза: {discipline['marked']}/{discipline['required_cases']} "
            f"({discipline['rate']:.1%}) — изобретённое помечено",
            f"  Попадание в контракт:    P={summary['precision']:.1%} "
            f"R={summary['recall']:.1%} F1={summary['f1']:.1%}",
            f"  PR-AUC (прокси по контракту): {summary['pr_auc']:.4f}",
            f"  Hallucination rate:      {summary['hallucination_rate']:.1%}",
            f"  Evidence coverage:       {summary['evidence_coverage']:.1%}",
            f"  Нарушений границ ролей:  {len(summary['boundary_violations'])} (цель: 0)",
            f"  Нарушений режима:        {len(summary['mode_violations'])} (цель: 0)",
        ]
    )
    if summary["boundary_violations"]:
        lines.append(f"    границы: {', '.join(summary['boundary_violations'])}")
    if summary["mode_violations"]:
        lines.append(f"    режим:   {', '.join(summary['mode_violations'])}")

    if summary["failed_cases"]:
        lines.extend(["", "Провалившиеся кейсы:"])
        lines.extend(f"  - {case_id}" for case_id in summary["failed_cases"])

    diff = summary.get("baseline_diff")
    if diff:
        lines.extend(
            [
                "",
                f"Baseline-diff ({diff['baseline']}):",
                f"  new:      {len(diff['new'])}"
                + (f" — {', '.join(diff['new'])}" if diff["new"] else ""),
                f"  known:    {len(diff['known'])}",
                f"  resolved: {len(diff['resolved'])}",
            ]
        )

    lines.extend(
        [
            "",
            "Интерпретация: провалы фиксируются как xfail(strict=True) в",
            "tests/test_eval_contract.py — не маскируются.",
        ]
    )
    return "\n".join(lines)


def _parse_args(argv: list[str]) -> tuple[list[str], bool, str | None, str | None]:
    """Разобрать аргументы CLI: позиционные и флаги.

    Args:
        argv: Аргументы командной строки (без имени программы).

    Returns:
        Кортеж (позиционные, --json, --baseline, --write-baseline).
    """
    positional: list[str] = []
    want_json = False
    baseline: str | None = None
    write_baseline: str | None = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--json":
            want_json = True
            index += 1
        elif arg in {"--baseline", "--write-baseline"} and index + 1 < len(argv):
            value = argv[index + 1]
            if arg == "--baseline":
                baseline = value
            else:
                write_baseline = value
            index += 2
        else:
            positional.append(arg)
            index += 1
    return positional, want_json, baseline, write_baseline


def main() -> int:
    """Точка входа CLI.

    Returns:
        0 — сводка построена; 1 — ошибка разбора.
    """
    positional, want_json, baseline_arg, write_baseline_arg = _parse_args(sys.argv[1:])
    if not positional:
        print(
            "Использование: summarize_eval.py <путь к JSON-отчёту> [--json] "
            "[--baseline <baseline.json>] [--write-baseline <baseline.json>]"
        )
        return 1

    report_path = Path(positional[0])
    baseline_path = Path(baseline_arg) if baseline_arg else None
    try:
        summary = summarize(report_path, baseline_path=baseline_path)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        if want_json:
            emit(ok=False, problems=[f"Не удалось разобрать отчёт: {exc}"], details={})
            return 1
        print(f"[FAIL] Не удалось разобрать отчёт: {exc}")
        return 1

    if write_baseline_arg:
        save_baseline(Path(write_baseline_arg), summary["failed_cases"])

    if want_json:
        emit(ok=True, problems=[], details=summary)
        return 0
    print(render(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())

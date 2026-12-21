"""Секция «Метрики eval» в README из последнего отчёта eval (METRICS-0.7).

Обновляет блок между маркерами ``<!-- METRICS:START -->`` и ``<!-- METRICS:END -->``
в README.md реальными числами последнего отчёта promptfoo (через
``summarize_eval.summarize``). Числа не выдумываются — принцип «число без
источника — не число».

Запуск: ``make metrics-readme`` (запись) или ``--check`` (проверка свежести).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.paths import EVAL_REPORT_FILE, REPO_ROOT  # noqa: E402
from summarize_eval import summarize  # noqa: E402

START = "<!-- METRICS:START -->"
END = "<!-- METRICS:END -->"
DEFAULT_README = REPO_ROOT / "README.md"


def render_block(summary: dict[str, Any]) -> str:
    """Собрать markdown-блок метрик из сводки summarize_eval.

    Args:
        summary: Словарь метрик от ``summarize``.

    Returns:
        Markdown-строки блока (без маркеров).
    """
    discipline = summary["fact_discipline"]
    lines = [
        "> Refreshed by `make metrics-readme` from the latest eval report.",
        "> Numbers are measured, not placeholders.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Cases | {summary['total']} |",
        f"| Passed / failed | {summary['passed']} / {summary['failed']} |",
        f"| Hit rate (pass_rate) | {summary['pass_rate']:.1%} |",
        f"| Contract precision | {summary['precision']:.1%} |",
        f"| Recall | {summary['recall']:.1%} |",
        f"| F1 | {summary['f1']:.1%} |",
        f"| PR-AUC (proxy) | {summary['pr_auc']:.4f} |",
        f"| Fact discipline | {discipline['marked']}/{discipline['required_cases']} "
        f"({discipline['rate']:.1%}) |",
        f"| Role-boundary violations | {len(summary['boundary_violations'])} |",
        f"| Mode violations | {len(summary['mode_violations'])} |",
    ]
    return "\n".join(lines)


def refresh_text(readme_text: str, block: str) -> str:
    """Заменить содержимое между маркерами на ``block``.

    Args:
        readme_text: Текст README.
        block: Новое содержимое блока.

    Returns:
        Обновлённый текст README.

    Raises:
        ValueError: Если маркеры не найдены или перепутаны.
    """
    if START not in readme_text or END not in readme_text:
        raise ValueError("В README нет маркеров METRICS:START/END")
    before, rest = readme_text.split(START, 1)
    if END not in rest:
        raise ValueError("В README нет закрывающего маркера METRICS:END")
    _, after = rest.split(END, 1)
    return f"{before}{START}\n{block}\n{END}{after}"


def main(argv: list[str] | None = None) -> int:
    """CLI: обновить README или проверить свежесть секции метрик.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — успех (или секция свежая); 1 — устарела/ошибка.
    """
    parser = argparse.ArgumentParser(description="Обновить секцию «Метрики eval» в README")
    parser.add_argument("--report", type=Path, default=EVAL_REPORT_FILE)
    parser.add_argument("--readme", type=Path, default=DEFAULT_README)
    parser.add_argument("--check", action="store_true", help="только проверить свежесть")
    args = parser.parse_args(argv)

    try:
        summary = summarize(args.report)
        original = args.readme.read_text(encoding="utf-8")
        updated = refresh_text(original, render_block(summary))
    except (FileNotFoundError, ValueError) as exc:
        print(f"[FAIL] metrics-readme: {exc}")
        return 1

    if args.check:
        if updated != original:
            print("metrics-readme: README устарел — выполните make metrics-readme")
            return 1
        print("metrics-readme: OK")
        return 0
    args.readme.write_text(updated, encoding="utf-8")
    print(f"metrics-readme: обновлено из {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

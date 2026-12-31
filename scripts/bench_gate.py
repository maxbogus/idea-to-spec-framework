"""CLI стенда замеров гейта (слой C): воспроизводимый отчёт A–E.

Зачем. `bench_gate.py` (в `idea_to_spec`) умеет рендерить подачи A–E, гонять
гейты и считать метрики. Этот скрипт — точка входа для Makefile:

    make bench-gate          # детерминированный mock-прогон + сверка со снимком
    make bench-gate-live     # реальная модель, отчёт в docs/evaluation/

Ручные числа из плана (`eval/golden/bench-gate.json`, `manual_reference`)
сверяются с живым отчётом детектором `compare_to_reference`:

    python3 scripts/bench_gate.py --check-reference \\
        --report docs/evaluation/bench-gate-qwen3-8b.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.bench_gate import (  # noqa: E402
    compare_to_reference,
    discover_runs,
    live_transport_factory,
    load_golden,
    mock_transport_factory,
    report_to_dict,
    run_bench,
)
from idea_to_spec.paths import REPO_ROOT  # noqa: E402


def _feed_ids(raw: str) -> list[str] | None:
    """Разобрать `--feed A,C` в список подач.

    Args:
        raw: Строка подач через запятую (пусто — все).

    Returns:
        Список идентификаторов или None (значит, «все»).
    """
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return items or None


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — успех; 1 — расхождение; 2 — нет входного отчёта.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mock",
        action="store_true",
        help="детерминированный стендовый транспорт (по умолчанию, если не --model)",
    )
    parser.add_argument("--model", default="", help="реальная модель Ollama: тег")
    parser.add_argument("--runs", type=Path, default=None, help="каталог прогонов (output)")
    parser.add_argument("--feed", default="", help="подачи через запятую (по умолчанию A–E)")
    parser.add_argument("--out", type=Path, default=None, help="куда записать отчёт JSON")
    parser.add_argument(
        "--check",
        action="store_true",
        help="сверить снимок mock-отчёта с eval/golden/bench-gate.json",
    )
    parser.add_argument(
        "--check-reference",
        action="store_true",
        help="сверить --report с ручными числами (детектор расхождений)",
    )
    parser.add_argument("--report", type=Path, default=None, help="отчёт для --check-reference")
    args = parser.parse_args(argv)

    if args.check_reference:
        if args.report is None or not args.report.is_file():
            print("--check-reference: нужен существующий --report", file=sys.stderr)
            return 2
        report = json.loads(args.report.read_text(encoding="utf-8"))
        problems = compare_to_reference(report, load_golden()["manual_reference"])
        for problem in problems:
            print(problem)
        if problems:
            print(f"расхождений с ручным эталоном: {len(problems)}", file=sys.stderr)
            return 1
        print("стенд: отчёт совпадает с ручным эталоном")
        return 0

    output_root = args.runs or (REPO_ROOT / "output")
    runs = discover_runs(output_root)
    factory = live_transport_factory(args.model) if args.model else mock_transport_factory

    report = run_bench(
        runs,
        feed_ids=_feed_ids(args.feed),
        transport_factory=factory,
    )
    data = report_to_dict(report)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"отчёт стенда -> {args.out}")

    if args.check:
        problems = compare_to_reference(data, load_golden()["mock_snapshot"])
        for problem in problems:
            print(problem)
        if problems:
            print(f"расхождений со снимком: {len(problems)}", file=sys.stderr)
            return 1
        print(f"стенд: снимок совпадает ({report.gates_total} гейтов)")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

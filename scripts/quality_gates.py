"""CLI обязательных quality-gates прогона (ATOM-5.4).

Запуск:
    python3 scripts/quality_gates.py output/auto-001 [--metrics metrics.json] [--json]

Код возврата: 0 — вердикт pass (все mandatory-гейты выполнены), 1 — fail.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.json_output import emit  # noqa: E402
from idea_to_spec.quality_gates import (  # noqa: E402
    evaluate_quality_gates,
    load_policy,
    render,
)


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию sys.argv[1:]).

    Returns:
        0 — вердикт pass; 1 — вердикт fail, невалидный override или ошибка.
    """
    parser = argparse.ArgumentParser(description="Quality gates прогона (mandatory na = fail)")
    parser.add_argument("run_dir", type=Path, help="Каталог прогона (output/<run>)")
    parser.add_argument(
        "--metrics",
        type=Path,
        default=None,
        help="JSON с измеренными метриками: {имя: число}",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    try:
        policy = load_policy(args.run_dir)
    except ValueError as exc:
        print(f"[FAIL] {exc}")
        return 1

    metrics: dict[str, float | None] = {}
    if args.metrics is not None:
        metrics = json.loads(args.metrics.read_text(encoding="utf-8"))

    result = evaluate_quality_gates(policy, args.run_dir, metrics)
    passed = result["verdict"] == "pass"
    if args.as_json:
        emit(
            ok=passed,
            problems=[f"провалено mandatory: {item}" for item in result["failed"]],
            details=result,
        )
    else:
        print(render(result))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

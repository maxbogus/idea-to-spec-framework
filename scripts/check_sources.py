"""CLI проверки папки источников прогона (PFA-0.3).

Запуск:
    python3 scripts/check_sources.py output/auto-006
    make check-sources RUN=auto-006
    make check-sources            # все прогоны (пропуск без sources/ — не ошибка)

Проверяет схему манифеста, дубли `source_id`, существование файла и `sha256`,
ссылки `S-NNN` в артефактах и правило статуса внешнего источника. Файлы `raw/`
без записи — предупреждение (пропуск с причиной). Код возврата: 0 — чисто или
пропуск; 1 — найдены дефекты.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.json_output import emit  # noqa: E402
from idea_to_spec.sources_check import check_run_sources  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию sys.argv[1:]).

    Returns:
        0 — проблем нет (или `sources/` нет — пропуск); 1 — есть дефекты.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="Каталог прогона (output/<run>)")
    parser.add_argument(
        "--json",
        action="store_true",
        help="машинный выход: schema_version, ok, problems, details",
    )
    args = parser.parse_args(argv)

    if not args.run_dir.is_dir():
        message = f"нет каталога прогона: {args.run_dir}"
        if args.json:
            emit(ok=False, problems=[message], details={"run": str(args.run_dir), "skipped": False})
        else:
            print(f"check-sources: FAILED — {message}", file=sys.stderr)
        return 1

    result = check_run_sources(args.run_dir)
    if args.json:
        emit(
            ok=not result.problems,
            problems=result.problems,
            details={
                "run": str(args.run_dir),
                "skipped": result.skipped,
                "sources": result.sources,
                "references": result.references,
                "quotes_checked": result.quotes_checked,
                "quotes_confirmed": result.quotes_confirmed,
                "warnings": result.warnings,
            },
        )
        return 0 if not result.problems else 1

    if result.skipped:
        print(f"check-sources: пропуск {args.run_dir.name} — sources/ нет (старый прогон)")
        return 0
    if result.problems:
        print(f"check-sources: FAILED ({args.run_dir}) — {len(result.problems)} проблем:")
        for problem in result.problems:
            print(f"  - {problem}")
        for warning in result.warnings:
            print(f"  ~ {warning}")
        return 1
    print(
        f"check-sources: OK ({args.run_dir}) — источников {result.sources}, "
        f"ссылок {result.references}, цитат {result.quotes_confirmed}/{result.quotes_checked}"
    )
    for warning in result.warnings:
        print(f"  ~ {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

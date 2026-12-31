"""CLI проверки папки источников прогона (PFA-0.3).

Запуск:
    python3 scripts/check_sources.py output/auto-006
    python3 scripts/check_sources.py output/auto-006 --review  # пересмотр по хешу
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
from idea_to_spec.sources_check import (  # noqa: E402
    check_run_sources,
    review_run_sources,
)


def _review(run_dir: Path, as_json: bool) -> int:
    """Пересмотр оснований по хешу (PFA-2.2).

    Args:
        run_dir: Каталог прогона.
        as_json: Машинный выход.

    Returns:
        0 — основания актуальны (или их нет); 1 — есть устаревшие.
    """
    reviews = review_run_sources(run_dir)
    stale = [item for item in reviews if item.changed]
    problems = [
        f"{item.source_id}: {item.file or '—'} — основание устарело (sha256 изменился)"
        for item in stale
    ]
    if as_json:
        emit(
            ok=not stale,
            problems=problems,
            details={
                "run": str(run_dir),
                "reviewed": len(reviews),
                "stale": len(stale),
                "items": [
                    {
                        "source_id": item.source_id,
                        "file": item.file,
                        "recorded": item.recorded,
                        "actual": item.actual,
                        "status": item.status,
                    }
                    for item in reviews
                ],
            },
        )
        return 1 if stale else 0
    if not reviews:
        print(f"check-sources review ({run_dir}): источников нет — пересматривать нечего")
        return 0
    print(f"check-sources review ({run_dir}):")
    for item in reviews:
        print(f"  {item.source_id} {item.file or '—'} — {item.status}")
    if stale:
        print(
            f"основания устарели: {len(stale)} из {len(reviews)} — сигнал человеку (PFA-2.2)"
        )
        return 1
    print(f"оснований устарело 0 из {len(reviews)} — всё актуально")
    return 0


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
    parser.add_argument(
        "--review",
        action="store_true",
        help="пересмотр оснований: сравнить sha256 манифеста с текущими файлами (PFA-2.2)",
    )
    args = parser.parse_args(argv)

    if not args.run_dir.is_dir():
        message = f"нет каталога прогона: {args.run_dir}"
        if args.json:
            emit(ok=False, problems=[message], details={"run": str(args.run_dir), "skipped": False})
        else:
            print(f"check-sources: FAILED — {message}", file=sys.stderr)
        return 1

    if args.review:
        return _review(args.run_dir, args.json)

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

"""CLI записи источника в append-only манифест (PFA-0.2).

Запуск:
    python3 scripts/record_source.py output/auto-002 --file brief.pdf --kind отчёт
    python3 scripts/record_source.py output/auto-002 --url https://example.com/report
    make record-source RUN=auto-002 FILE=...

Пишет `sources/manifest.jsonl` (одна запись JSON на строку, append-only) и
кладёт файл источника в `sources/raw/`. `--file` и `--url` взаимоисключающие.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.source_manifest import (  # noqa: E402
    DEFAULT_STATUS,
    SourceError,
    record_file,
    record_url,
)


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию sys.argv[1:]).

    Returns:
        0 — запись добавлена; 1 — ошибка записи (файла нет, id занят, robots).
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="Каталог прогона (output/<run>)")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="Файл источника (копируется в sources/raw/)")
    source.add_argument("--url", default="", help="URL страницы (проверяется robots.txt)")
    parser.add_argument("--source-id", default=None, help="Явный source_id S-NNN (занятый — ошибка)")
    parser.add_argument("--kind", default="документ", help="Вид источника")
    parser.add_argument("--license", default="unknown", help="Права на использование")
    parser.add_argument("--status", default=DEFAULT_STATUS, help="Статус записи")
    parser.add_argument("--note", default="", help="Пояснение")
    parser.add_argument("--added-by", default="unknown", help="Кто добавил")
    parser.add_argument("--retrieved", default=None, help="Дата получения ГГГГ-ММ-ДД")
    args = parser.parse_args(argv)
    try:
        if args.file is not None:
            entry = record_file(
                args.run_dir,
                args.file,
                kind=args.kind,
                license_=args.license,
                status=args.status,
                note=args.note,
                added_by=args.added_by,
                source_id=args.source_id,
                retrieved=args.retrieved,
            )
        else:
            entry = record_url(
                args.run_dir,
                args.url,
                kind=args.kind,
                license_=args.license,
                status=args.status,
                note=args.note,
                added_by=args.added_by,
                source_id=args.source_id,
                retrieved=args.retrieved,
            )
    except SourceError as exc:
        print(f"record_source: {exc}", file=sys.stderr)
        return 1
    print(f"записан {entry['source_id']}: {entry['file']} (sha256 {str(entry['sha256'])[:12]}…)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

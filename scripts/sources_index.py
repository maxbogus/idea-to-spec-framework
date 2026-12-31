"""Генерация `sources/index.md` из манифеста (PFA-2.3).

Запуск:
    python3 scripts/sources_index.py output/auto-006
    make sources-index RUN=auto-006

Человеческое оглавление источников: таблица «id, название, дата, статус, где
использован» строится из `sources/manifest.jsonl` (последняя запись по id) и
ссылок `S-*` в артефактах прогона. Источник истины — манифест; файл полностью
генерируемый, правки вручную не поддерживаются. Повторная сборка идемпотентна:
файл переписывается, только если содержимое изменилось.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.sources_check import write_sources_index  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию sys.argv[1:]).

    Returns:
        0 — успех (или пропуск без источников); 1 — нет каталога прогона.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="Каталог прогона (output/<run>)")
    args = parser.parse_args(argv)

    if not args.run_dir.is_dir():
        print(f"sources-index: нет каталога прогона: {args.run_dir}", file=sys.stderr)
        return 1
    path, changed = write_sources_index(args.run_dir)
    if path is None:
        print(f"sources-index: пропуск {args.run_dir.name} — источников нет")
        return 0
    status = "записан" if changed else "без изменений"
    print(f"sources-index: {path} — {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

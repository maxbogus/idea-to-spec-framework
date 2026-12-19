"""Генерация раздела Шаг 3 в `prompts/start.md` из `prompts/pipeline.yaml`.

Зачем. Порядок этапов нужен в двух видах: машине — стабильные id и поля
(`prompts/pipeline.yaml`), человеку — таблица в точке входа
(`prompts/start.md`, Шаг 3). Держать два источника правды нельзя: они
разъедутся, и пропущенный этап заметит только человек. Поэтому YAML —
источник, таблица Шага 3 — производная, как `prompts/gate-checklists.md`.

Запуск:
- `python3 scripts/render_pipeline.py --write` — перегенерировать Шаг 3;
- `python3 scripts/render_pipeline.py --check` — проверить, что не устарел.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec.paths import REPO_ROOT  # noqa: E402
from idea_to_spec.pipeline import (  # noqa: E402
    START_MD,
    check_section,
    render_section,
    replace_section,
)


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — успех; 1 — Шаг 3 устарел или не описывает этап из YAML (`--check`).
    """
    parser = argparse.ArgumentParser(description="Генерация раздела Шаг 3 из pipeline.yaml")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="записать Шаг 3 в start.md")
    mode.add_argument("--check", action="store_true", help="проверить актуальность")
    args = parser.parse_args(argv)

    if args.check:
        problems = check_section(args.root)
        if problems:
            print("check-pipeline: FAILED")
            for problem in problems:
                print(f"  {problem}")
            return 1
        print("check-pipeline: OK")
        return 0

    start_path = args.root / START_MD
    text = start_path.read_text(encoding="utf-8")
    start_path.write_text(replace_section(text, render_section(args.root)), encoding="utf-8")
    print(f"pipeline-index: записан раздел Шаг 3 в {START_MD.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

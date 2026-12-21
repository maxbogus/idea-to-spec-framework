"""Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from idea_to_spec.json_output import emit


class NoRunsError(RuntimeError):
    """Прогоны не найдены: проверять нечего, и это не тихий успех."""


def _disk_runs(root: Path) -> list[str]:
    """Прогоны, лежащие на диске (каталоги верхнего уровня).

    Служебные каталоги (`.git`) прогонами не считаются.
    """
    return sorted(
        path.name for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")
    )


def _git_runs(root: Path) -> list[str]:
    """Прогоны, отслеживаемые git внутри root.

    Returns:
        Отсортированные идентификаторы прогонов; пустой список — git не
        применим (не репозиторий) или под root ничего не отслеживается.

    Raises:
        NoRunsError: git недоступен.
    """
    if shutil.which("git") is None:
        return []
    probe = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        return []
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files"],
        capture_output=True,
        text=True,
        check=False,
    )
    if listed.returncode != 0:
        return []
    return sorted({line.split("/", 1)[0] for line in listed.stdout.splitlines() if line.strip()})


#: Значения-заглушки в таблице метрик: свежий scaffold оставляет «—».
_PLACEHOLDER_VALUES = frozenset({"", "-", "—", "–"})


def _populated(path: Path) -> bool:
    """Отличить заполненный прогон от свежего чертежа.

    Свежий `make scaffold` содержит шаблонные файлы и по определению не
    проходит `check_run`; если считать его прогоном, `make check` падает сразу
    после scaffold. Заполненный прогон выдаёт себя рендером диаграмм или
    строкой «Модель» с реальным значением в таблице метрик `run-report.md`
    (у шаблона там заглушка «—»).
    """

    if list((path / "diagrams").glob("*.png")):
        return True
    report = path / "run-report.md"
    if not report.is_file():
        return False
    for line in report.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] == "Модель":
            return cells[1] not in _PLACEHOLDER_VALUES
    return False


def discover_runs(root: Path) -> list[str]:
    """Определить, какие прогоны проверять.

    Логика: отслеживаемые git прогоны + заполненные прогоны на диске.
    Раньше брались только отслеживаемые: новый прогон до `git add` молча
    выпадал из `make check-runs` (измерено на `auto-005`). Пустой scaffold
    по-прежнему пропускается — иначе гейт падал бы сразу после `make scaffold`.

    Args:
        root: Каталог прогонов (`OUT_ROOT`).

    Returns:
        Отсортированные идентификаторы прогонов.

    Raises:
        NoRunsError: каталога нет, либо в нём нет ни одного прогона.
    """
    if not root.is_dir():
        raise NoRunsError(f"нет каталога прогонов: {root}")

    tracked = _git_runs(root)
    on_disk = _disk_runs(root)
    runs = sorted(set(tracked) | {name for name in on_disk if _populated(root / name)})
    if not runs:
        runs = on_disk
    if not runs:
        raise NoRunsError(
            f"в {root} нет прогонов: сначала `make scaffold RUN=<id>`, "
            "затем `make check-run RUN=<id>`"
        )
    return runs


def main(argv: list[str] | None = None) -> int:
    """Напечатать список прогонов (по одному в строке)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default="output", help="каталог прогонов")
    parser.add_argument(
        "--json",
        action="store_true",
        help="машинный выход: schema_version, ok, problems, details",
    )
    args = parser.parse_args(argv)

    out_root = str(args.root)
    try:
        runs = discover_runs(Path(args.root))
    except NoRunsError as error:
        if args.json:
            emit(
                ok=False,
                problems=[str(error)],
                details={"out_root": out_root, "run_count": 0, "runs": []},
            )
        else:
            print(f"check-runs: FAILED — {error}", file=sys.stderr)
        return 1

    if args.json:
        emit(
            ok=True,
            problems=[],
            details={"out_root": out_root, "run_count": len(runs), "runs": runs},
        )
        return 0

    for run in runs:
        print(run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

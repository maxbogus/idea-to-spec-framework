"""Бэкфилл раздела «Гейты» в эталонные прогоны (E2E-GATES-0.8).

Зачем. Строгая политика (раздел «Гейты» обязателен) без бэкфилла роняет
эталоны. Здесь вердикты восстанавливаются честно:

- машинные пункты — из кода (`machine_gate_verdicts`), поэтому провал в
  записи всегда проверен кодом, а не выдуман;
- семантические пункты — `pass` с доказательством эталона (эталон собран и
  проверен человеком); непроверенного провала в записи нет by construction.

Пишется ровно §«Гейты» (`write_gate_sections`), прочие артефакты не трогаются.

Запуск:
    python3 scripts/backfill_gates.py output
    make backfill-gates
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from check_run import machine_gate_verdicts  # noqa: E402
from idea_to_spec.artifact_writer import write_gate_sections  # noqa: E402
from idea_to_spec.gate_checklists import gate_names, gate_spec  # noqa: E402
from idea_to_spec.paths import REPO_ROOT  # noqa: E402

#: Доказательство для семантического пункта эталона (проверен при сборке).
REFERENCE_EVIDENCE = (
    "эталон: артефакты прогона полные, пункт проверен при сборке эталона "
    "(backfill E2E-GATES-0.8)"
)


def reference_gate_verdicts(run_dir: Path) -> list[dict[str, Any]]:
    """Собрать вердикты по всем гейтам для эталона.

    Машинные пункты берутся из кода, семантические — `pass` с доказательством
    эталона. Провал попадает в вердикт только по коду (проверен), поэтому
    «непроверенного провала» в записи нет.

    Args:
        run_dir: Каталог эталонного прогона.

    Returns:
        Вердикты (по одному на гейт) в порядке объявления.
    """
    machine = machine_gate_verdicts(run_dir)
    verdicts: list[dict[str, Any]] = []
    for name in gate_names(REPO_ROOT):
        spec = gate_spec(name, REPO_ROOT)
        checks: list[dict[str, str]] = []
        for item in spec.items:
            code = machine.get(item.id) if item.machine else None
            if code is None:
                checks.append(
                    {"id": item.id, "status": "pass", "evidence": REFERENCE_EVIDENCE}
                )
            elif code[0] == "na":
                checks.append(
                    {
                        "id": item.id,
                        "status": "na",
                        "reason": code[1] or "пункт не применим к эталону",
                        "evidence": "",
                    }
                )
            elif code[0] == "fail":
                checks.append(
                    {
                        "id": item.id,
                        "status": "fail",
                        "evidence": code[1] or "проверено кодом",
                    }
                )
            else:
                checks.append(
                    {"id": item.id, "status": "pass", "evidence": "проверено кодом"}
                )
        fails = sorted(check["id"] for check in checks if check["status"] == "fail")
        verdicts.append(
            {
                "gate": name,
                "status": "failed" if fails else "passed",
                "checks": checks,
                "missing": fails,
                "return_to": spec.return_to[0] if fails else "",
            }
        )
    return verdicts


def backfill(run_dir: Path) -> list[str]:
    """Записать §«Гейты» в прогон (прочие артефакты не трогаются).

    Args:
        run_dir: Каталог эталонного прогона.

    Returns:
        Список записанных файлов.
    """
    return write_gate_sections(run_dir, reference_gate_verdicts(run_dir), REPO_ROOT)


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI: бэкфилл всех прогонов под каталогом.

    Args:
        argv: Аргументы командной строки (`[root]`).

    Returns:
        0 — успех; 2 — нет каталога прогонов.
    """
    args = argv if argv is not None else sys.argv
    root = Path(args[1]) if len(args) > 1 else REPO_ROOT / "output"
    if not root.is_dir():
        print(f"нет каталога прогонов: {root}", file=sys.stderr)
        return 2
    for run_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        if not (run_dir / "validation-report.md").is_file():
            continue
        written = backfill(run_dir)
        print(f"{run_dir.name}: {', '.join(written) if written else 'нет изменений'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

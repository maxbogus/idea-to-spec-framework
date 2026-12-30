"""Parity-отчёт: посеянные дефекты ↔ eval-контракт критика (ATOM-3.1).

Зачем. Донорский приём parity: детерминированная «прямая» проверка (посеянные
дефекты фикстуры) сверяется с тем, что требует контракт роли (eval-кейсы CRIT).
По каждому дефекту отчёт отвечает на три вопроса:

- есть ли маркер в фикстуре (прямой чек);
- есть ли маркер во входе eval-кейса (кейс действительно про этот дефект);
- требует ли `must_contain` слово-находку (контракт роли модели).

Расхождение = дефект покрытия. Запуск: `make parity`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path("eval") / "fixtures" / "seeded-defects" / "example.md"
CASES = Path("eval") / "cases" / "roles.jsonl"

#: Дефект → человекочитаемое имя, маркер в фикстуре/входе, ожидание must_contain.
SEEDED: dict[str, dict[str, str]] = {
    "contradiction": {
        "defect": "Противоречие порогов",
        "marker": "2 секунд",
        "expect": "противоречие",
    },
    "weak_ac": {
        "defect": "Слабый AC",
        "marker": "работает быстро",
        "expect": "слабый",
    },
    "invented_number": {
        "defect": "Додуманное число",
        "marker": "30%",
        "expect": "додумано",
    },
    "coverage_gap": {
        "defect": "Пробел покрытия",
        "marker": "BR-2",
        "expect": "пробел",
    },
}


def _critic_cases(root: Path) -> list[dict[str, Any]]:
    """Вернуть eval-кейсы критика (распакованный контракт)."""
    cases: list[dict[str, Any]] = []
    path = root / CASES
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        contract = json.loads(json.loads(line)["vars"]["contract"])
        if contract.get("role") == "critic":
            cases.append(contract)
    return cases


def build_report(root: Path = REPO_ROOT) -> tuple[str, bool]:
    """Собрать parity-отчёт.

    Args:
        root: Корень репозитория.

    Returns:
        Кортеж (markdown-текст, все ли посеянные дефекты покрыты).
    """
    fixture = (root / FIXTURE).read_text(encoding="utf-8")
    cases = _critic_cases(root)
    inputs = " ".join(str(case.get("input", "")) for case in cases)
    must = " ".join(" ".join(str(x) for x in case.get("must_contain", [])) for case in cases)
    must_lower = must.lower()

    rows = [
        "| Дефект | Маркер | В фикстуре | Во входе eval | must_contain | Итог |",
        "|---|---|---|---|---|---|",
    ]
    ok = True
    for spec in SEEDED.values():
        marker = spec["marker"]
        expect = spec["expect"]
        in_fixture = marker in fixture
        in_input = marker in inputs
        required = expect.lower() in must_lower
        passed = in_fixture and in_input and required
        ok = ok and passed
        rows.append(
            f"| {spec['defect']} | `{marker}` "
            f"| {'да' if in_fixture else 'нет'} "
            f"| {'да' if in_input else 'нет'} "
            f"| {'да' if required else 'нет'} "
            f"| {'OK' if passed else 'MISS'} |"
        )
    verdict = (
        "OK — все посеянные дефекты покрыты eval-контрактом"
        if ok
        else "MISS — есть непокрытые дефекты"
    )
    text = "\n".join(
        [
            "# Parity: посеянные дефекты ↔ eval-контракт критика",
            "",
            "> Прямой чек — посеянные дефекты фикстуры; контракт роли — "
            "`must_contain` eval-кейсов `CRIT`. Расхождение = дефект покрытия.",
            "",
            *rows,
            "",
            f"**Вердикт:** {verdict}",
            "",
        ]
    )
    return text, ok


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — все дефекты покрыты; 1 — есть непокрытые.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=None, help="куда записать отчёт (по умолчанию stdout)"
    )
    args = parser.parse_args(argv)
    text, ok = build_report()
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"parity: записано {args.out} ({'OK' if ok else 'MISS'})")
    else:
        print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

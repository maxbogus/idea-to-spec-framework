"""Parity-отчёт «прямой чек ↔ контракт роли» (ATOM-3.1).

Зачем. Фикстура seeded-defects — прямой чек дефектов требований; eval-контракт
критика — то, что обязана ловить роль модели. Отчёт сверяет их и падает, если
дефект остался без покрытия.
"""

from __future__ import annotations

import sys
from typing import Any

from idea_to_spec.paths import REPO_ROOT

DEFECTS = ("Противоречие порогов", "Слабый AC", "Додуманное число", "Пробел покрытия")


def _module() -> Any:
    scripts = str(REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import parity_report

    return parity_report


def test_parity_report_covers_all_seeded_defects() -> None:
    """Все посеянные дефекты покрыты eval-контрактом (итог OK)."""
    text, ok = _module().build_report(REPO_ROOT)
    assert ok, text
    assert "MISS" not in text
    for defect in DEFECTS:
        assert defect in text, f"в отчёте нет дефекта: {defect}"


def test_makefile_exposes_parity_target() -> None:
    """Makefile содержит цель parity (скрипт подключён, а не забыт)."""
    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "parity:" in text
    assert "parity_report.py" in text

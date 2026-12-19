"""Разметка пунктов гейта: машинные (код) vs семантические (модель) — E2E-GATES-0.2.

Зачем. Корень ложных провалов — конструкция, а не модель: 17 пунктов из 34
`check_run` уже проверяет структурой/кодом (`_check_j_persons`,
`_check_nfr_measurability`, `_check_adr` и т.д.). Эти пункты нельзя отдавать
модели — иначе вердикт выдумывается там, где код прав. Остальные 17 —
семантические, их проверяет модель.

Тест-сторож: число машинных и семантических пунктов совпадает с решением, и
разметка не дрейфует незаметно.
"""

from __future__ import annotations

from idea_to_spec.gate_checklists import CHECKLISTS_MD, GateItem, load_gates
from idea_to_spec.paths import REPO_ROOT

#: Решение о разметке (E2E-GATES-0.2 + F047): 17 машинных пунктов из 34.
MACHINE_IDS = {
    "BA-02",
    "BA-04",
    "BA-05",
    "BA-09",
    "SA-01",
    "SA-02",
    "SA-06",
    "SA-07",
    "SA-09",
    "SA-10",
    "SP-02",
    "SP-03",
    "SP-04",
    "SP-05",
    "SP-06",
    "SP-08",
    "SP-09",
}


def _items() -> list[GateItem]:
    """Все пункты всех гейтов одним списком."""
    return [item for spec in load_gates(REPO_ROOT).values() for item in spec.items]


def test_machine_and_semantic_counts() -> None:
    """17 машинных, 17 семантических; разметка совпадает с решением."""
    items = _items()
    machine = {item.id for item in items if item.machine}
    assert len(items) == 34
    assert machine == MACHINE_IDS, f"расхождение разметки: {machine ^ MACHINE_IDS}"
    assert len(machine) == 17
    assert len(items) - len(machine) == 17


def test_representative_machine_and_semantic() -> None:
    """Якоря разметки: известные машинные — код, известные семантические — модель."""
    by_id = {item.id: item for item in _items()}
    for item_id in ("BA-04", "SA-01", "SA-09", "SP-02", "SP-09"):
        assert by_id[item_id].machine is True, item_id
    for item_id in ("BA-01", "SA-03", "SP-01", "SP-10"):
        assert by_id[item_id].machine is False, item_id


def test_markdown_shows_verifier() -> None:
    """Справочник показывает, кто проверяет пункт."""
    text = (REPO_ROOT / CHECKLISTS_MD).read_text(encoding="utf-8")
    assert "проверяет: код" in text
    assert "проверяет: модель" in text

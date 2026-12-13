"""Бэкфилл §«Гейты» в эталонные прогоны — E2E-GATES-0.8.

Зачем. Строгая политика (раздел «Гейты» обязателен) без бэкфилла роняет
эталоны. Проверяется, что бэкфилл:

- собирает контрактно-валидные вердикты по всем трём гейтам;
- пишет вердикты так, что `check_run` остаётся зелёным (записанное сходится
  с кодом);
- на реальном машинном провале (sdd-001, SP-06) честно записывает `failed`
  с этим id, а не выдумывает прохождение;
- не трогает прочие артефакты прогона.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from backfill_gates import backfill, reference_gate_verdicts

from check_run import check_run
from idea_to_spec.gate_checklists import validate_gate_payload
from idea_to_spec.paths import REPO_ROOT


def _copy_run(tmp_path: Path, run_id: str) -> Path:
    """Скопировать эталон во временный каталог (реальный output не трогаем)."""
    target = tmp_path / run_id
    shutil.copytree(REPO_ROOT / "output" / run_id, target)
    return target


def test_reference_verdicts_are_contract_valid(tmp_path: Path) -> None:
    """Вердикты по всем трём гейтам проходят контракт."""
    verdicts = reference_gate_verdicts(_copy_run(tmp_path, "auto-001"))
    assert {verdict["gate"] for verdict in verdicts} == {"BA-gate", "SA-gate", "Spec-gate"}
    for verdict in verdicts:
        assert validate_gate_payload(verdict) == [], verdict["gate"]


def test_backfill_then_check_run_is_green(tmp_path: Path) -> None:
    """После бэкфилла чистый эталон остаётся согласованным."""
    run = _copy_run(tmp_path, "auto-001")
    written = backfill(run)
    assert "validation-report.md" in written
    assert "run-report.md" in written
    assert check_run(run) == []


def test_backfill_records_machine_gap_honestly(tmp_path: Path) -> None:
    """Реальный машинный провал (SP-06) записывается как failed, а не pass."""
    run = _copy_run(tmp_path, "sdd-001")
    spec_gate = next(
        verdict
        for verdict in reference_gate_verdicts(run)
        if verdict["gate"] == "Spec-gate"
    )
    assert spec_gate["status"] == "failed"
    assert "SP-06" in spec_gate["missing"]
    assert validate_gate_payload(spec_gate) == []
    backfill(run)
    assert check_run(run) == []


def test_backfill_does_not_touch_other_artifacts(tmp_path: Path) -> None:
    """Бэкфилл меняет §«Гейты», прочие артефакты не трогает."""
    run = _copy_run(tmp_path, "auto-001")
    before = (run / "personas.md").read_bytes()
    backfill(run)
    assert (run / "personas.md").read_bytes() == before

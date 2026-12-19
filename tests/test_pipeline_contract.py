"""Контракт конвейера прогона: `prompts/pipeline.yaml` и Шаг 3 `prompts/start.md`.

Зачем. Порядок этапов жил только прозой в `prompts/start.md` (Шаг 3): его
решал оркестратор сам, поэтому пропущенный этап замечал только человек.
Теперь этапы — машиночитаемый `prompts/pipeline.yaml`, а таблица Шага 3 —
производная от него (как `prompts/gate-checklists.md` из YAML). Тест фиксирует:

1. `pipeline.yaml` описывает каждый этап полями роль / вход / выход / гейт после /
   `return_to`; id этапа — из enum `stage` оркестратора, а `return_to` гейта
   совпадает с `prompts/gate-checklists.yaml`;
2. таблица Шага 3 в `start.md` совпадает с рендером из `pipeline.yaml`;
3. `make check-pipeline` падает, если этап из `pipeline.yaml` не описан в
   `start.md`.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from idea_to_spec.gate_checklists import load_gates
from idea_to_spec.paths import PROMPTS_DIR, REPO_ROOT
from idea_to_spec.pipeline import (
    END_MARKER,
    PIPELINE_YAML,
    START_MARKER,
    START_MD,
    check_section,
    load_pipeline,
    replace_section,
)

#: Скрипт-рендерер раздела Шаг 3.
RENDER_SCRIPT = REPO_ROOT / "scripts" / "render_pipeline.py"


def _orchestrator_stages() -> set[str]:
    """Вернуть значения enum `stage` из `prompts/orchestrator.md`."""
    text = (PROMPTS_DIR / "orchestrator.md").read_text(encoding="utf-8")
    match = re.search(r'"stage"\s*:\s*"([^"]+)"', text)
    assert match is not None, "не найден enum stage в prompts/orchestrator.md"
    return set(match.group(1).split("|"))


def _run_render(*args: str) -> subprocess.CompletedProcess[str]:
    """Запустить `render_pipeline.py` с переданными аргументами."""
    return subprocess.run(
        [sys.executable, str(RENDER_SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=REPO_ROOT,
        check=False,
    )


def _minimal_root(tmp_path: Path, stages_yaml: str, start_text: str) -> Path:
    """Собрать минимальный корень с `prompts/pipeline.yaml` и `prompts/start.md`."""
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "pipeline.yaml").write_text(stages_yaml, encoding="utf-8")
    (prompts / "start.md").write_text(start_text, encoding="utf-8")
    return tmp_path


# --- YAML: поля этапов -------------------------------------------------------


def test_spec_gate_follows_plan_stage() -> None:
    """Spec-gate стоит на этапе plan, а не на validation.

    SP-02 (traceability-matrix) и SP-03 (risk-register) заполняет Project
    Manager на этапе plan; гейт до plan падал бы всегда.
    """
    stages = {stage.id: stage for stage in load_pipeline(REPO_ROOT)}
    assert stages["validation"].gate == ""
    assert stages["plan"].gate == "Spec-gate"
    ids = [stage.id for stage in load_pipeline(REPO_ROOT)]
    assert ids.index("validation") < ids.index("plan")


def test_pipeline_yaml_lists_stages_with_required_fields() -> None:
    """Каждый этап описан: id, имя, роль, вход, выход; id из enum оркестратора."""
    stages = load_pipeline(REPO_ROOT)
    assert stages, "prompts/pipeline.yaml: нет этапов"
    ids = [stage.id for stage in stages]
    assert len(ids) == len(set(ids)), f"дубликаты id этапов: {ids}"
    known = _orchestrator_stages()
    for stage in stages:
        assert stage.id in known, f"{stage.id}: нет в enum stage оркестратора"
        assert stage.name, f"{stage.id}: нет display-имени"
        assert stage.role, f"{stage.id}: нет роли"
        assert stage.input, f"{stage.id}: нет входа"
        assert stage.output, f"{stage.id}: нет выхода"
        if stage.gate:
            assert stage.return_to, f"{stage.id}: гейт есть, а return_to пуст"
        else:
            assert not stage.return_to, f"{stage.id}: return_to без гейта"


def test_gated_stage_return_to_matches_gate_checklists() -> None:
    """`gate` этапа есть в `gate-checklists.yaml`, а `return_to` с ним совпадает."""
    gates = load_gates(REPO_ROOT)
    for stage in load_pipeline(REPO_ROOT):
        if not stage.gate:
            continue
        assert stage.gate in gates, f"{stage.id}: гейт {stage.gate!r} не описан"
        assert stage.return_to == gates[stage.gate].return_to, (
            f"{stage.id}: return_to расходится с {stage.gate}"
        )


# --- start.md Шаг 3 — производная от YAML ------------------------------------


def test_start_md_step3_is_rendered_from_pipeline_yaml() -> None:
    """Раздел Шаг 3 актуален и содержит каждый этап из `pipeline.yaml`."""
    assert check_section(REPO_ROOT) == []
    text = (REPO_ROOT / START_MD).read_text(encoding="utf-8")
    assert START_MARKER in text and END_MARKER in text
    for stage in load_pipeline(REPO_ROOT):
        assert stage.name in text, f"{stage.id}: этап не описан в Шаге 3"


def test_check_pipeline_fails_when_stage_missing_from_start(tmp_path: Path) -> None:
    """Этап в YAML, но не в Шаге 3 — `check-pipeline` падает и называет этап."""
    yaml_with_extra = (
        "stages:\n"
        "  - id: intake\n"
        "    name: Intake\n"
        "    role: [prompts/orchestrator.md]\n"
        "    input: [идея пользователя]\n"
        "    output: [brief.md]\n"
        "  - id: security\n"
        "    name: Security\n"
        "    role: [prompts/roles/architect.md]\n"
        "    input: [spec.md]\n"
        "    output: [threat-model.md]\n"
    )
    start = (
        "# start\n\n## Шаг 3. Конвейер\n\n"
        f"{START_MARKER}\n"
        "| Этап | Роль + промпт | Вход | Выход | Гейт после | Возврат |\n"
        "|---|---|---|---|---|---|\n"
        "| Intake | `prompts/orchestrator.md` | идея пользователя | `brief.md` | — | — |\n"
        f"{END_MARKER}\n"
    )
    root = _minimal_root(tmp_path, yaml_with_extra, start)
    problems = check_section(root)
    assert problems, "check_section не увидел этап Security, которого нет в Шаге 3"
    assert any("Security" in problem for problem in problems), problems

    completed = _run_render("--check", "--root", str(root))
    assert completed.returncode == 1
    assert "check-pipeline: FAILED" in completed.stdout
    assert "Security" in completed.stdout


def test_render_roundtrip_rewrites_step3_and_check_passes(tmp_path: Path) -> None:
    """`--write` перегенерирует Шаг 3 из YAML; после этого `--check` зелёный."""
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "pipeline.yaml").write_text(
        (REPO_ROOT / PIPELINE_YAML).read_text(encoding="utf-8"), encoding="utf-8"
    )
    start_src = (REPO_ROOT / START_MD).read_text(encoding="utf-8")
    (prompts / "start.md").write_text(replace_section(start_src, "STALE"), encoding="utf-8")
    assert check_section(tmp_path), "устаревший блок должен валить проверку"

    write = _run_render("--write", "--root", str(tmp_path))
    assert write.returncode == 0, write.stderr

    check = _run_render("--check", "--root", str(tmp_path))
    assert check.returncode == 0, check.stdout
    assert "check-pipeline: OK" in check.stdout


def test_make_check_pipeline_target_is_wired() -> None:
    """`make check-pipeline` существует и вызывает рендерер с `--check`."""
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "check-pipeline:" in makefile
    assert "render_pipeline.py --check" in makefile

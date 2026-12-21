"""Сборщик диаграмм `.mmd` из артефактов прогона (DOR-0.2).

Детерминированные тесты без модели и сети: артефакты пишутся в tmp, сборщик
строит диаграммы, контракт `check_dor` (профиль full) подтверждает полноту.
"""

from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from check_dor import FULL_DIAGRAMS, check_dor
from idea_to_spec import pipeline
from idea_to_spec.diagram_builder import DERIVABLE, NA_FALLBACK, build_diagrams
from idea_to_spec.paths import REPO_ROOT


def _run(tmp_path: Path) -> Path:
    """Пустой каталог прогона с `diagrams/`."""
    run_dir = tmp_path / "run"
    (run_dir / "diagrams").mkdir(parents=True)
    return run_dir


def _scaffold(run_dir: Path, tier: str = "full") -> None:
    """Развернуть каркас прогона во временный каталог."""
    result = subprocess.run(
        [
            "bash",
            str(REPO_ROOT / "scripts" / "scaffold-run.sh"),
            run_dir.name,
            tier,
            "",
            str(run_dir.parent),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_builder_covers_full_profile() -> None:
    """Сборщик + NA-фолбэк покрывают ровно диаграммы профиля full."""
    assert set(DERIVABLE) | set(NA_FALLBACK) == set(FULL_DIAGRAMS)


def test_use_case_and_sequence_from_use_cases(tmp_path: Path) -> None:
    """use-case и sequence строятся из таблицы `use-cases.md`."""
    run_dir = _run(tmp_path)
    (run_dir / "personas.md").write_text(
        """| Персона | Роль | Контекст | Задача | Что мешает | Синтетика? |
|---|---|---|---|---|---|
| P-1 «Студент» | Учащийся | B2C | вести заметки | забывает | да |
""",
        encoding="utf-8",
    )
    (run_dir / "use-cases.md").write_text(
        """| ID | Актор | Цель | Предусловие | Шаги | Постусловие |
|---|---|---|---|---|---|
| UC-1 | P-1 | создать заметку (J-1) | вход | открыть приложение; ввести текст; сохранить | сохранено |
""",
        encoding="utf-8",
    )
    result = build_diagrams(run_dir, declare_missing=False)

    assert "use-case.mmd" in result.built
    use_case = (run_dir / "diagrams" / "use-case.mmd").read_text(encoding="utf-8")
    assert "UC-1 создать заметку" in use_case
    assert "P-1 «Студент»" in use_case
    sequence = (run_dir / "diagrams" / "sequence.mmd").read_text(encoding="utf-8")
    assert "A->>S: ввести текст" in sequence


def test_cjm_from_stage_table(tmp_path: Path) -> None:
    """cjm.mmd — лента этапов из `cjm.md`."""
    run_dir = _run(tmp_path)
    (run_dir / "cjm.md").write_text(
        """## Таблица этапов

| Этап | Touchpoint | Действие | Эмоция | Боль | Возможность |
|---|---|---|---|---|---|
| 1. Осознание | реклама | увидел | 🙂 | нет | да |
| 2. Вход | экран | вошёл | 😐 | долго | быстро |
""",
        encoding="utf-8",
    )
    result = build_diagrams(run_dir, declare_missing=False)

    assert "cjm.mmd" in result.built
    text = (run_dir / "diagrams" / "cjm.mmd").read_text(encoding="utf-8")
    assert 'S1["1. Осознание"] --> S2["2. Вход"]' in text


def test_er_not_applicable_when_no_entities(tmp_path: Path) -> None:
    """Нет сущностей в §6 — er объявляется NA, скелет удаляется."""
    run_dir = _run(tmp_path)
    (run_dir / "diagrams" / "er.mmd").write_text("erDiagram\n", encoding="utf-8")
    (run_dir / "spec.md").write_text(
        "## 6. Данные и безопасность\n\n### Сущности\n\nне определено — допущение\n",
        encoding="utf-8",
    )
    (run_dir / "run-report.md").write_text(
        """## Пакеты диаграмм

```json
{"not_applicable": {}}
```
""",
        encoding="utf-8",
    )
    result = build_diagrams(run_dir)

    assert "er" in result.not_applicable
    assert not (run_dir / "diagrams" / "er.mmd").exists()
    report = (run_dir / "run-report.md").read_text(encoding="utf-8")
    assert '"er"' in report


def test_er_built_from_entities_table(tmp_path: Path) -> None:
    """Сущности заданы таблицей в §6 — er.mmd строится, не NA."""
    run_dir = _run(tmp_path)
    (run_dir / "spec.md").write_text(
        """## 6. Данные и безопасность

### Сущности

| Сущность | Атрибуты |
|---|---|
| User | id |
| Note | id, user_id |
""",
        encoding="utf-8",
    )
    result = build_diagrams(run_dir, declare_missing=False)

    assert "er.mmd" in result.built
    text = (run_dir / "diagrams" / "er.mmd").read_text(encoding="utf-8")
    assert "USER" in text and "NOTE" in text
    assert "er" not in result.not_applicable


def test_c4_and_dfd_from_spec(tmp_path: Path) -> None:
    """C4 и DFD строятся из §9 (`components`, `processes`) и §5."""
    run_dir = _run(tmp_path)
    (run_dir / "personas.md").write_text(
        """| Персона | Роль |
|---|---|
| P-1 «Студент» | Учащийся |
""",
        encoding="utf-8",
    )
    (run_dir / "spec.md").write_text(
        """## 5. Интеграции

| Откуда | Куда | Контракт |
|---|---|---|
| Notes API | Sync Service | REST/JSON |
| — | сервис синхронизации | — |

## 9. Архитектура и процессы

**Слои / компоненты (C4):**

- Notes API — создание и чтение заметок
- Sync Service — синхронизация между устройствами

**Процессы (DFD уровень 1):**

1. Notes API → Sync Service: REST/JSON

**Хранилища (DFD / ER):**

- не определено — допущение
""",
        encoding="utf-8",
    )
    result = build_diagrams(run_dir, declare_missing=False)

    for name in ("c4-context", "c4-container", "c4-component", "dfd-context", "dfd-level1"):
        assert f"{name}.mmd" in result.built
    container = (run_dir / "diagrams" / "c4-container.mmd").read_text(encoding="utf-8")
    assert "Notes API" in container and "Sync Service" in container
    assert "Rel(c1, c2" in container
    dfd = (run_dir / "diagrams" / "dfd-level1.mmd").read_text(encoding="utf-8")
    assert "P1 -->" in dfd


def test_gantt_and_dependency_graph_from_plan(tmp_path: Path) -> None:
    """gantt и dependency-graph строятся из `plan.json`."""
    run_dir = _run(tmp_path)
    (run_dir / "plan.json").write_text(
        json.dumps(
            {
                "tasks": [
                    {"id": "T-1", "title": "API", "depends_on": []},
                    {"id": "T-2", "title": "Клиент", "depends_on": ["T-1"]},
                ],
                "roadmap": ["MVP: API", "beta"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = build_diagrams(run_dir, declare_missing=False)

    assert "gantt.mmd" in result.built and "dependency-graph.mmd" in result.built
    gantt = (run_dir / "diagrams" / "gantt.mmd").read_text(encoding="utf-8")
    assert "MVP — API" in gantt
    dep = (run_dir / "diagrams" / "dependency-graph.mmd").read_text(encoding="utf-8")
    assert 'T1["T-1 API"]' in dep
    assert "T1 --> T2" in dep


def test_bpmn_pair_mmd_and_xml(tmp_path: Path) -> None:
    """bpmn-process.mmd и канонический .bpmn строятся из шагов UC."""
    run_dir = _run(tmp_path)
    (run_dir / "use-cases.md").write_text(
        """| ID | Актор | Цель | Предусловие | Шаги | Постусловие |
|---|---|---|---|---|---|
| UC-1 | P-1 | создать заметку | — | открыть; ввести; сохранить | — |
""",
        encoding="utf-8",
    )
    result = build_diagrams(run_dir, declare_missing=False)

    assert "bpmn-process.mmd" in result.built
    assert "bpmn-process.bpmn" in result.built
    bpmn = (run_dir / "diagrams" / "bpmn-process.bpmn").read_text(encoding="utf-8")
    root = ET.fromstring(bpmn)
    assert root.tag.endswith("definitions")
    assert 'name="сохранить"' in bpmn


def test_missing_run_dir_is_noop(tmp_path: Path) -> None:
    """Отсутствующий каталог — пустой итог, без создания файлов."""
    missing = tmp_path / "nope"
    result = build_diagrams(missing)
    assert result.built == ()
    assert result.not_applicable == ()
    assert not missing.exists()


def test_pipeline_builds_full_run(tmp_path: Path) -> None:
    """`run_pipeline` (как make run) строит диаграммы; check_dor full — зелёный."""
    from test_e2e_pipeline import _mock_answers

    run_dir = tmp_path / "auto-new"
    _scaffold(run_dir, "full")
    answers = _mock_answers()

    def role_of(prompt: str) -> str:
        marker = "Роль: "
        start = prompt.find(marker) + len(marker)
        return prompt[start : prompt.find(".", start)].strip()

    contracts = {role: {"role": role, "mode": "auto", "input": "идея"} for role in answers}
    run = pipeline.run_pipeline(
        run_dir,
        contracts,
        call_model=lambda prompt: json.dumps(answers[role_of(prompt)], ensure_ascii=False),
        report=True,
    )

    assert "use-case.mmd" in run.written
    assert check_dor(run_dir, "full") == []

    first = (run_dir / "diagrams" / "use-case.mmd").read_text(encoding="utf-8")
    build_diagrams(run_dir)
    second = (run_dir / "diagrams" / "use-case.mmd").read_text(encoding="utf-8")
    assert first == second

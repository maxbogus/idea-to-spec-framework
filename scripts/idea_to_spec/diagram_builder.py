"""Детерминированный сборщик диаграмм `.mmd` из артефактов прогона (DOR-0.2).

Зачем. `scaffold-run.sh` копирует шаблоны диаграмм в `diagrams/` как скелеты, а
`artifact_writer` пишет только текстовые артефакты (`.md`/`.json`). Поэтому
машинный прогон (`make run`) оставлял `.mmd` пустышками (дефект DOR-0.1): файл
есть, а содержимое — шаблон. Этот модуль — третий шаг: читает уже собранные
артефакты прогона и строит из них диаграммы.

Правило «диаграмма — производная из ID»: узлы берутся из артефакта, а не
придумываются. Если источника нет — диаграмма не строится; условно
неприменимые (`er`, `dfd-level2`, `dfd-level3`, `c4-deployment`) и диаграммы
без источника (`gantt`, `dependency-graph`) объявляются `not_applicable` с
причиной в `run-report.md` §«Пакеты диаграмм».

Источники (по `skills/diagram-generation/references/diagram-catalog.md`):

- `use-cases.md` → `use-case`, `sequence`, `bpmn-process` (`.mmd` + `.bpmn`),
  `activity`;
- `spec.md` §6 → `er`; §9 → `c4-context/container/component`,
  `dfd-context/level1`;
- `cjm.md` → `cjm`;
- `plan.json` → `gantt`, `dependency-graph`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: Файл отчёта прогона: там объявляются неприменимые диаграммы.
RUN_REPORT = "run-report.md"

#: Раздел отчёта с декларацией применимости (тот же, что читает `check_dor`).
_APPLICABILITY_SECTION_RE = re.compile(r"(?ms)^## Пакеты диаграмм[ \t]*$(.*?)(?=^## |\Z)")
#: JSON-блок внутри раздела.
_JSON_BLOCK_RE = re.compile(r"```json\n(.*?)```", re.S)
#: Ключ декларации применимости.
NOT_APPLICABLE_KEY = "not_applicable"

#: Диаграммы, которые сборщик умеет строить из артефактов (без расширения).
DERIVABLE: tuple[str, ...] = (
    "use-case",
    "sequence",
    "cjm",
    "er",
    "c4-context",
    "c4-container",
    "c4-component",
    "dfd-context",
    "dfd-level1",
    "bpmn-process",
    "activity",
    "gantt",
    "dependency-graph",
)

#: Диаграммы без источника объявляются `not_applicable` с этой причиной.
NA_FALLBACK: dict[str, str] = {
    "er": "сущности не заданы — spec.md §6 «Сущности»: не определено — допущение",
    "dfd-level2": "spec.md §9 не задаёт декомпозицию процессов на под-процессы",
    "dfd-level3": "spec.md §9 не задаёт декомпозицию под-процессов",
    "c4-deployment": "spec.md §14 (инфраструктура и зоны доверия) не заполнен",
    "gantt": "plan.json не задаёт roadmap/tasks — Gantt не строится",
    "dependency-graph": "plan.json не задаёт depends_on — рёбер зависимостей нет",
}

_UC_RE = re.compile(r"^UC-\d+$")
_PERSONA_RE = re.compile(r"^(P-\d+)")
_NUMBERED_RE = re.compile(r"^\d+\.\s+(.+)$")
_BULLET_RE = re.compile(r"^-\s+(.+)$")


@dataclass(frozen=True)
class DiagramBuild:
    """Итог сборки диаграмм.

    Attributes:
        built: Записанные файлы (`use-case.mmd`, `bpmn-process.bpmn`, …).
        not_applicable: Диаграммы, объявленные неприменимыми (с причиной).
    """

    built: tuple[str, ...] = ()
    not_applicable: tuple[str, ...] = ()


@dataclass(frozen=True)
class UseCase:
    """Сценарий из `use-cases.md`."""

    id: str
    actor: str
    goal: str
    steps: tuple[str, ...]


@dataclass(frozen=True)
class Persona:
    """Персона из `personas.md`."""

    id: str
    label: str
    role: str


@dataclass(frozen=True)
class Process:
    """Процесс DFD из `spec.md` §9."""

    source: str
    target: str
    contract: str
    text: str


@dataclass
class _Ctx:
    """Разобранные артефакты прогона (вход всех сборщиков)."""

    use_cases: list[UseCase] = field(default_factory=list)
    personas: list[Persona] = field(default_factory=list)
    cjm_stages: list[str] = field(default_factory=list)
    components: list[tuple[str, str]] = field(default_factory=list)
    processes: list[Process] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    integrations: list[tuple[str, str]] = field(default_factory=list)
    plan: dict[str, Any] = field(default_factory=dict)


def _table_cells(line: str) -> list[str]:
    """Ячейки markdown-строки таблицы (пусто, если строка не табличная)."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    return [cell.strip() for cell in stripped.strip("|").split("|")]


def _is_separator(cells: list[str]) -> bool:
    """Строка-разделитель таблицы (`|---|---|`)."""
    return bool(cells) and all(set(cell) <= set("-: ") for cell in cells)


def _section_lines(text: str, heading_prefix: str) -> list[str]:
    """Строки раздела `## <heading_prefix>...` без самого заголовка."""
    result: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip().startswith(heading_prefix)
            continue
        if inside:
            result.append(line)
    return result


def _block_after(lines: list[str], marker: str) -> list[str]:
    """Строки блока после маркера до следующего заголовка или жирного маркера."""
    for index, line in enumerate(lines):
        if marker in line:
            block: list[str] = []
            for nxt in lines[index + 1 :]:
                stripped = nxt.strip()
                if stripped.startswith("#") or stripped.startswith("**"):
                    break
                block.append(nxt)
            return block
    return []


def _strip_jobs(goal: str) -> str:
    """Убрать из цели ссылку на работы `(J-1, J-2)` для подписи узла."""
    return re.sub(r"\s*\(J-[^)]*\)\s*$", "", goal).strip()


def _parse_use_cases(text: str) -> list[UseCase]:
    """Сценарии из таблицы `use-cases.md`."""
    result: list[UseCase] = []
    for line in text.splitlines():
        cells = _table_cells(line)
        if len(cells) < 5 or not _UC_RE.match(cells[0]):
            continue
        steps = tuple(step.strip() for step in cells[4].split(";") if step.strip())
        result.append(
            UseCase(id=cells[0], actor=cells[1], goal=_strip_jobs(cells[2]), steps=steps)
        )
    return result


def _parse_personas(text: str) -> list[Persona]:
    """Персоны из таблицы `personas.md`."""
    result: list[Persona] = []
    for line in text.splitlines():
        cells = _table_cells(line)
        if not cells:
            continue
        match = _PERSONA_RE.match(cells[0])
        if match is None:
            continue
        role = cells[1] if len(cells) > 1 else ""
        result.append(Persona(id=match.group(1), label=cells[0], role=role))
    return result


def _parse_cjm_stages(text: str) -> list[str]:
    """Этапы из таблицы `cjm.md` §«Таблица этапов»."""
    stages: list[str] = []
    for line in _section_lines(text, "## Таблица этапов"):
        cells = _table_cells(line)
        if not cells or _is_separator(cells) or cells[0] == "Этап":
            continue
        if cells[0]:
            stages.append(cells[0])
    return stages


def _parse_components(text: str) -> list[tuple[str, str]]:
    """Компоненты C4 из `spec.md` §9 (список `- Имя — описание`)."""
    components: list[tuple[str, str]] = []
    for line in _block_after(text.splitlines(), "Слои / компоненты (C4)"):
        match = _BULLET_RE.match(line.strip())
        if match is None:
            continue
        body = match.group(1).strip()
        if not body or body.lower().startswith("не определено"):
            continue
        name, _, description = body.partition(" — ")
        if name.strip():
            components.append((name.strip(), description.strip()))
    return components


def _parse_processes(text: str) -> list[Process]:
    """Процессы DFD уровня 1 из `spec.md` §9."""
    processes: list[Process] = []
    for line in _block_after(text.splitlines(), "Процессы (DFD уровень 1)"):
        match = _NUMBERED_RE.match(line.strip())
        if match is None:
            continue
        body = match.group(1).strip()
        if "→" in body:
            left, _, right = body.partition("→")
            target, _, contract = right.strip().partition(": ")
            processes.append(
                Process(
                    source=left.strip(),
                    target=target.strip(),
                    contract=contract.strip(),
                    text=body,
                )
            )
        else:
            processes.append(Process(source="", target="", contract="", text=body))
    return processes


def _parse_entities(text: str) -> list[str]:
    """Сущности из `spec.md` §6 «Сущности» (список или таблица)."""
    names: list[str] = []
    section = _section_lines(text, "## 6.")
    for line in _block_after(section, "### Сущности"):
        stripped = line.strip()
        if not stripped or stripped.startswith(">"):
            continue
        if stripped.lower().startswith("не определено"):
            continue
        if stripped.startswith("- "):
            body = stripped[2:].strip()
            if not body or body.lower().startswith("не определено"):
                continue
            name = re.split(r"\s+[—–-]\s+|:", body.strip("- ").strip())[0].strip()
            if name:
                names.append(name)
        elif stripped.startswith("|"):
            cells = _table_cells(stripped)
            if not cells or _is_separator(cells) or cells[0].lower() in {"сущность", "entity"}:
                continue
            names.append(cells[0])
    return names


def _parse_integrations(text: str) -> list[tuple[str, str]]:
    """Пары «откуда → куда» из `spec.md` §5 (для внешних систем C4)."""
    pairs: list[tuple[str, str]] = []
    for line in _section_lines(text, "## 5."):
        cells = _table_cells(line)
        if len(cells) < 2 or _is_separator(cells) or cells[0] == "Откуда":
            continue
        pairs.append((cells[0], cells[1]))
    return pairs


def _read(path: Path) -> str:
    """Прочитать файл как UTF-8 или вернуть пустую строку."""
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _load_context(run_dir: Path) -> _Ctx:
    """Прочитать артефакты прогона и разобрать их в `_Ctx`."""
    spec = _read(run_dir / "spec.md")
    plan: dict[str, Any] = {}
    plan_path = run_dir / "plan.json"
    if plan_path.is_file():
        try:
            parsed = json.loads(plan_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            parsed = {}
        if isinstance(parsed, dict):
            plan = parsed
    return _Ctx(
        use_cases=_parse_use_cases(_read(run_dir / "use-cases.md")),
        personas=_parse_personas(_read(run_dir / "personas.md")),
        cjm_stages=_parse_cjm_stages(_read(run_dir / "cjm.md")),
        components=_parse_components(spec),
        processes=_parse_processes(spec),
        entities=_parse_entities(spec),
        integrations=_parse_integrations(spec),
        plan=plan,
    )


def _mmd(value: str) -> str:
    """Безопасный текст для подписи Mermaid (кавычки и переводы строк)."""
    return value.replace('"', "'").replace("\n", " ").strip()


def _xml_attr(value: str) -> str:
    """Экранировать текст для XML-атрибута."""
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _ident(value: str) -> str:
    """Идентификатор узла Mermaid из произвольной строки."""
    return re.sub(r"[^A-Za-z0-9_]", "", value) or "X"


def _persona_label(ctx: _Ctx, actor_id: str) -> str:
    """Подпись актора: имя персоны из `personas.md` или его id."""
    for persona in ctx.personas:
        if persona.id == actor_id:
            return persona.label
    return actor_id or "Пользователь"


def _external_names(ctx: _Ctx) -> list[str]:
    """Внешние системы: имена из §5, которых нет среди компонентов §9."""
    known = {name for name, _ in ctx.components}
    names: list[str] = []
    for left, right in ctx.integrations:
        for candidate in (right, left):
            if not candidate or candidate == "—" or candidate in known:
                continue
            if candidate not in names:
                names.append(candidate)
    return names


def _component_rows(ctx: _Ctx) -> list[tuple[str, str, str]]:
    """Тройки (id, имя, описание) для контейнеров/компонентов C4."""
    return [
        (f"c{index}", name, description)
        for index, (name, description) in enumerate(ctx.components, 1)
    ]


def _process_relations(ctx: _Ctx) -> list[tuple[str, str, str]]:
    """Рёбра §9 по именам компонентов: (id_from, id_to, подпись)."""
    by_name = {name: cid for cid, name, _ in _component_rows(ctx)}
    edges: list[tuple[str, str, str]] = []
    for process in ctx.processes:
        source = by_name.get(process.source)
        target = by_name.get(process.target)
        if source and target and source != target:
            edges.append((source, target, process.contract or "вызов"))
    return edges


def _build_use_case(ctx: _Ctx) -> str | None:
    """`use-case.mmd`: акторы и UC из `use-cases.md`."""
    if not ctx.use_cases:
        return None
    actors: list[str] = []
    for uc in ctx.use_cases:
        actor = uc.actor or "Пользователь"
        if actor not in actors:
            actors.append(actor)
    actor_var = {actor: f"A{index}" for index, actor in enumerate(actors, 1)}
    lines = [
        "usecase-beta",
        "    %% Источник: use-cases.md (UC-*) и personas.md (P-*)",
        "    direction LR",
    ]
    for actor in actors:
        lines.append(f'    actor {actor_var[actor]}("{_mmd(_persona_label(ctx, actor))}")')
    lines.append('    systemBoundary "Система"')
    uc_var: dict[str, str] = {}
    for index, uc in enumerate(ctx.use_cases, 1):
        var = f"UC{index}"
        uc_var[uc.id] = var
        lines.append(f'        {var}("{_mmd(f"{uc.id} {uc.goal}")}")')
    lines.append("    end")
    for uc in ctx.use_cases:
        actor = uc.actor or "Пользователь"
        lines.append(f"    {actor_var[actor]} --> {uc_var[uc.id]}")
    return "\n".join(lines) + "\n"


def _build_sequence(ctx: _Ctx) -> str | None:
    """`sequence.mmd`: main_flow первого сценария со шагами."""
    uc = next((item for item in ctx.use_cases if item.steps), None)
    if uc is None:
        return None
    actor = uc.actor or "Пользователь"
    lines = [
        "sequenceDiagram",
        f"    %% Источник: {uc.id} main_flow (use-cases.md)",
        f"    actor A as {_mmd(_persona_label(ctx, actor))}",
        "    participant S as Система",
    ]
    for step in uc.steps:
        lines.append(f"    A->>S: {_mmd(step)}")
    return "\n".join(lines) + "\n"


def _build_cjm(ctx: _Ctx) -> str | None:
    """`cjm.mmd`: лента этапов из `cjm.md`."""
    if not ctx.cjm_stages:
        return None
    lines = ["flowchart LR", "    %% Источник: cjm.md (этапы) + personas.md + jtbd.md"]
    if len(ctx.cjm_stages) == 1:
        lines.append(f'    S1["{_mmd(ctx.cjm_stages[0])}"]')
        return "\n".join(lines) + "\n"
    for index in range(1, len(ctx.cjm_stages)):
        left, right = ctx.cjm_stages[index - 1], ctx.cjm_stages[index]
        lines.append(f'    S{index}["{_mmd(left)}"] --> S{index + 1}["{_mmd(right)}"]')
    return "\n".join(lines) + "\n"


def _build_er(ctx: _Ctx) -> str | None:
    """`er.mmd`: сущности из `spec.md` §6."""
    if not ctx.entities:
        return None
    lines = ["erDiagram", "    %% Источник: spec.md §6 (сущности)"]
    for name in ctx.entities:
        lines.append(f"    {_ident(name).upper()}")
    return "\n".join(lines) + "\n"


def _build_c4_context(ctx: _Ctx) -> str | None:
    """`c4-context.mmd`: персона + система + внешние системы из §9/§5."""
    if not ctx.components and not ctx.processes:
        return None
    externals = _external_names(ctx)
    lines = ["C4Context", "  title C1 — System Context: Система"]
    for index, persona in enumerate(ctx.personas, 1):
        description = persona.role or "Пользователь"
        lines.append(f'  Person(p{index}, "{_mmd(persona.label)}", "{_mmd(description)}")')
    lines.append('  System(system, "Система", "Продукт")')
    for index, name in enumerate(externals, 1):
        lines.append(f'  System_Ext(ext{index}, "{_mmd(name)}", "Внешняя система")')
    for index in range(1, len(ctx.personas) + 1):
        lines.append(f'  Rel(p{index}, system, "Использует", "HTTPS")')
    for index in range(1, len(externals) + 1):
        lines.append(f'  Rel(system, ext{index}, "Вызов", "HTTPS")')
    lines.append('  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="3")')
    return "\n".join(lines) + "\n"


def _build_c4_container(ctx: _Ctx) -> str | None:
    """`c4-container.mmd`: контейнеры из компонентов §9 и связи §5/§9."""
    if not ctx.components:
        return None
    rows = _component_rows(ctx)
    lines = ["C4Container", "  title C2 — Container: Система"]
    for index, persona in enumerate(ctx.personas, 1):
        description = persona.role or "Пользователь"
        lines.append(f'  Person(p{index}, "{_mmd(persona.label)}", "{_mmd(description)}")')
    lines.append('  System_Boundary(system, "Система") {')
    for cid, name, description in rows:
        lines.append(
            f'    Container({cid}, "{_mmd(name)}", "{_mmd(description or "Компонент")}", "Component")'
        )
    lines.append("  }")
    for index, name in enumerate(_external_names(ctx), 1):
        lines.append(f'  System_Ext(ext{index}, "{_mmd(name)}", "Внешняя система")')
    if rows and ctx.personas:
        for index in range(1, len(ctx.personas) + 1):
            lines.append(f'  Rel(p{index}, {rows[0][0]}, "Использует", "HTTPS")')
    for source, target, label in _process_relations(ctx):
        lines.append(f'  Rel({source}, {target}, "{_mmd(label)}", "internal")')
    lines.append('  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="3")')
    return "\n".join(lines) + "\n"


def _build_c4_component(ctx: _Ctx) -> str | None:
    """`c4-component.mmd`: компоненты из §9 и связи между ними."""
    if not ctx.components:
        return None
    rows = _component_rows(ctx)
    lines = [
        "C4Component",
        "  title C3 — Component: Система",
        '  System_Boundary(system, "Система") {',
    ]
    for cid, name, description in rows:
        lines.append(
            f'    Component({cid}, "{_mmd(name)}", "{_mmd(description or "Компонент")}", "Component")'
        )
    lines.append("  }")
    for source, target, label in _process_relations(ctx):
        lines.append(f'  Rel({source}, {target}, "{_mmd(label)}", "internal")')
    lines.append('  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")')
    return "\n".join(lines) + "\n"


def _build_dfd_context(ctx: _Ctx) -> str | None:
    """`dfd-context.mmd`: DFD уровень 0 (контекст)."""
    if not ctx.components and not ctx.processes:
        return None
    lines = [
        "flowchart TB",
        "    %% Источник: personas.md + spec.md §9. DFD уровень 0 (контекст).",
        "    classDef external fill:#e1f5ff,stroke:#0277bd,stroke-width:2px",
        "    classDef process fill:#c8e6c9,stroke:#2e7d32,stroke-width:2px",
        "    classDef storage fill:#fff9c4,stroke:#f57f17,stroke-width:2px",
    ]
    for index, persona in enumerate(ctx.personas, 1):
        lines.append(f'    U{index}["{_mmd(persona.label)}"]:::external')
    lines.append('    subgraph System["Система"]')
    lines.append("        style System fill:#e8f5e9,stroke:#1b5e20,stroke-width:3px")
    lines.append('        P0["0. Система"]:::process')
    lines.append("    end")
    externals = _external_names(ctx)
    for index, name in enumerate(externals, 1):
        lines.append(f'    EXT{index}["{_mmd(name)}"]:::external')
    for index in range(1, len(ctx.personas) + 1):
        lines.append(f'    U{index} -->|"вход"| P0')
        lines.append(f'    P0 -->|"выход"| U{index}')
    for index in range(1, len(externals) + 1):
        lines.append(f'    P0 -->|"вызов"| EXT{index}')
    return "\n".join(lines) + "\n"


def _build_dfd_level1(ctx: _Ctx) -> str | None:
    """`dfd-level1.mmd`: процессы и связи из §9."""
    if not ctx.components and not ctx.processes:
        return None
    nodes: list[tuple[str, str]] = []
    id_by_name: dict[str, str] = {}

    def ensure(name: str) -> str | None:
        """Завести узел по имени процесса; вернуть его id."""
        clean = name.strip()
        if not clean or clean == "—":
            return None
        if clean not in id_by_name:
            node_id = f"P{len(nodes) + 1}"
            id_by_name[clean] = node_id
            nodes.append((node_id, clean))
        return id_by_name[clean]

    for name, _description in ctx.components:
        ensure(name)
    edges: list[tuple[str, str, str]] = []
    for process in ctx.processes:
        source = ensure(process.source)
        target = ensure(process.target)
        if source and target and source != target:
            edges.append((source, target, process.contract or process.text))
    if not nodes:
        return None
    lines = [
        "flowchart LR",
        "    %% Источник: spec.md §9. DFD уровень 1 (декомпозиция).",
        "    classDef external fill:#e1f5ff,stroke:#0277bd,stroke-width:2px",
        "    classDef process fill:#c8e6c9,stroke:#2e7d32,stroke-width:2px",
        "    classDef storage fill:#fff9c4,stroke:#f57f17,stroke-width:2px",
    ]
    for node_id, name in nodes:
        lines.append(f'    {node_id}["{_mmd(name)}"]:::process')
    for source, target, label in edges:
        lines.append(f'    {source} -->|"{_mmd(label)}"| {target}')
    return "\n".join(lines) + "\n"


def _build_activity(ctx: _Ctx) -> str | None:
    """`activity.mmd`: ключевой поток (шаги первого сценария)."""
    uc = next((item for item in ctx.use_cases if item.steps), None)
    if uc is None:
        return None
    lines = ["flowchart TD", f"    %% Источник: use-cases.md ({uc.id}) — ключевой поток"]
    lines.append(f'    Start((Начало)) --> S1["{_mmd(uc.steps[0])}"]')
    for index in range(1, len(uc.steps)):
        lines.append(f'    S{index} --> S{index + 1}["{_mmd(uc.steps[index])}"]')
    lines.append(f"    S{len(uc.steps)} --> End((Конец))")
    return "\n".join(lines) + "\n"


def _build_gantt(ctx: _Ctx) -> str | None:
    """`gantt.mmd`: дорожная карта из `plan.json` (`roadmap`, иначе `tasks`)."""
    roadmap = ctx.plan.get("roadmap")
    entries: list[str] = []
    if isinstance(roadmap, list) and roadmap:
        entries = [str(item).strip() for item in roadmap if str(item).strip()]
    if not entries:
        tasks = ctx.plan.get("tasks")
        if isinstance(tasks, list):
            entries = [
                f"{task.get('id')} {task.get('title', '')}".strip()
                for task in tasks
                if isinstance(task, dict) and task.get("id")
            ]
    if not entries:
        return None
    lines = [
        "gantt",
        "    %% Источник: plan.json (roadmap)",
        "    title Roadmap",
        "    dateFormat YYYY-MM-DD",
        "    section План",
    ]
    for index, entry in enumerate(entries, 1):
        safe = entry.replace(":", " —").replace(";", ",").strip()
        if index == 1:
            lines.append(f"    {safe} :m1, 2026-01-01, 3d")
        else:
            lines.append(f"    {safe} :m{index}, after m{index - 1}, 3d")
    return "\n".join(lines) + "\n"


def _build_dependency_graph(ctx: _Ctx) -> str | None:
    """`dependency-graph.mmd`: узлы-задачи и рёбра `depends_on` из `plan.json`."""
    tasks = ctx.plan.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        return None
    tasks_list = [task for task in tasks if isinstance(task, dict) and task.get("id")]
    if not tasks_list:
        return None
    node_by_id: dict[str, str] = {}
    labels: dict[str, str] = {}
    for task in tasks_list:
        tid = str(task.get("id")).strip()
        node_by_id[tid] = _ident(tid)
        labels[tid] = f"{tid} {task.get('title', '')}".strip()
    edges: list[tuple[str, str]] = []
    for task in tasks_list:
        tid = str(task.get("id")).strip()
        deps = task.get("depends_on")
        if isinstance(deps, list):
            for dep in deps:
                source = str(dep).strip()
                if source in node_by_id and source != tid:
                    edges.append((node_by_id[source], node_by_id[tid]))
    if not edges:
        return None
    lines = ["flowchart LR", "    %% Источник: plan.json (tasks[], depends_on)"]
    for tid, node in node_by_id.items():
        lines.append(f'    {node}["{_mmd(labels[tid])}"]')
    for source, target in edges:
        lines.append(f"    {source} --> {target}")
    return "\n".join(lines) + "\n"


def _bpmn_xml(steps: tuple[str, ...]) -> str:
    """Канонический BPMN 2.0 XML для линейного потока шагов."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL"'
        ' id="Definitions_pipeline" targetNamespace="http://bpmn.io/schema/bpmn">',
        '  <bpmn:process id="Process_Pipeline" isExecutable="false" name="Процесс">',
        '    <bpmn:startEvent id="StartEvent_1" name="Начало">',
        "      <bpmn:outgoing>Flow_1</bpmn:outgoing>",
        "    </bpmn:startEvent>",
    ]
    for index, step in enumerate(steps, 1):
        lines.append(f'    <bpmn:userTask id="Task_{index}" name="{_xml_attr(step)}">')
        lines.append(f"      <bpmn:incoming>Flow_{index}</bpmn:incoming>")
        lines.append(f"      <bpmn:outgoing>Flow_{index + 1}</bpmn:outgoing>")
        lines.append("    </bpmn:userTask>")
    count = len(steps)
    lines.append('    <bpmn:endEvent id="EndEvent_1" name="Конец">')
    lines.append(f"      <bpmn:incoming>Flow_{count + 1}</bpmn:incoming>")
    lines.append("    </bpmn:endEvent>")
    lines.append(
        '    <bpmn:sequenceFlow id="Flow_1" sourceRef="StartEvent_1" targetRef="Task_1"/>'
    )
    for index in range(1, count):
        lines.append(
            f'    <bpmn:sequenceFlow id="Flow_{index + 1}"'
            f' sourceRef="Task_{index}" targetRef="Task_{index + 1}"/>'
        )
    lines.append(
        f'    <bpmn:sequenceFlow id="Flow_{count + 1}"'
        f' sourceRef="Task_{count}" targetRef="EndEvent_1"/>'
    )
    lines.append("  </bpmn:process>")
    lines.append("</bpmn:definitions>")
    return "\n".join(lines) + "\n"


def _build_bpmn_pair(ctx: _Ctx) -> tuple[str, str] | None:
    """`bpmn-process.mmd` + `.bpmn`: линейный поток шагов ключевого сценария."""
    uc = next((item for item in ctx.use_cases if item.steps), None)
    if uc is None:
        return None
    steps = uc.steps
    lines = [
        "flowchart LR",
        f"    %% Источник: {uc.id} main_flow (use-cases.md). Приближение BPMN.",
        f'    Start((Начало)) --> S1["{_mmd(steps[0])}"]',
    ]
    for index in range(1, len(steps)):
        lines.append(f'    S{index} --> S{index + 1}["{_mmd(steps[index])}"]')
    lines.append(f"    S{len(steps)} --> End((Конец))")
    return "\n".join(lines) + "\n", _bpmn_xml(steps)


def _merge_not_applicable(run_dir: Path, mapping: dict[str, str]) -> None:
    """Дописать `not_applicable` в `run-report.md` §«Пакеты диаграмм»."""
    report = run_dir / RUN_REPORT
    if not report.is_file():
        return
    text = report.read_text(encoding="utf-8")
    match = _APPLICABILITY_SECTION_RE.search(text)
    if match is None:
        block = {NOT_APPLICABLE_KEY: mapping}
        appended = (
            "\n\n## Пакеты диаграмм\n\n```json\n"
            + json.dumps(block, ensure_ascii=False, indent=2)
            + "\n```\n"
        )
        report.write_text(text.rstrip() + appended, encoding="utf-8")
        return
    section = match.group(0)
    json_match = _JSON_BLOCK_RE.search(section)
    if json_match is None:
        block = {NOT_APPLICABLE_KEY: mapping}
        insert = "\n```json\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n\n"
        report.write_text(
            text.replace(section, section.rstrip("\n") + insert, 1), encoding="utf-8"
        )
        return
    try:
        data = json.loads(json_match.group(1))
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    existing = data.get(NOT_APPLICABLE_KEY)
    not_applicable = existing if isinstance(existing, dict) else {}
    not_applicable.update(mapping)
    data[NOT_APPLICABLE_KEY] = not_applicable
    new_section = (
        section[: json_match.start(1)]
        + json.dumps(data, ensure_ascii=False, indent=2)
        + section[json_match.end(1) :]
    )
    report.write_text(text.replace(section, new_section, 1), encoding="utf-8")


def _declare_missing(run_dir: Path, built: set[str]) -> list[str]:
    """Объявить `not_applicable` диаграммы без источника и убрать их скелеты."""
    if not (run_dir / "spec.md").is_file():
        return []
    diagrams_dir = run_dir / "diagrams"
    missing: dict[str, str] = {}
    for name, reason in NA_FALLBACK.items():
        if f"{name}.mmd" in built:
            continue
        missing[name] = reason
    if not missing:
        return []
    for name in missing:
        stub = diagrams_dir / f"{name}.mmd"
        if stub.is_file():
            stub.unlink()
    _merge_not_applicable(run_dir, missing)
    return sorted(missing)


_BUILDERS: dict[str, Callable[[_Ctx], str | None]] = {
    "use-case": _build_use_case,
    "sequence": _build_sequence,
    "cjm": _build_cjm,
    "er": _build_er,
    "c4-context": _build_c4_context,
    "c4-container": _build_c4_container,
    "c4-component": _build_c4_component,
    "dfd-context": _build_dfd_context,
    "dfd-level1": _build_dfd_level1,
    "activity": _build_activity,
    "gantt": _build_gantt,
    "dependency-graph": _build_dependency_graph,
}


def build_diagrams(
    run_dir: Path,
    *,
    declare_missing: bool = True,
) -> DiagramBuild:
    """Собрать диаграммы `.mmd`/`.bpmn` из артефактов прогона.

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        declare_missing: Объявлять `not_applicable` диаграммы без источника.

    Returns:
        `DiagramBuild`: записанные файлы и объявленные неприменимыми диаграммы.
    """
    if not run_dir.is_dir():
        return DiagramBuild()
    ctx = _load_context(run_dir)
    diagrams_dir = run_dir / "diagrams"
    built: list[str] = []

    def write(name: str, content: str) -> None:
        """Записать файл диаграммы и запомнить его имя."""
        diagrams_dir.mkdir(parents=True, exist_ok=True)
        (diagrams_dir / name).write_text(content, encoding="utf-8")
        built.append(name)

    for name, builder in _BUILDERS.items():
        content = builder(ctx)
        if content:
            write(f"{name}.mmd", content)
    pair = _build_bpmn_pair(ctx)
    if pair is not None:
        write("bpmn-process.mmd", pair[0])
        write("bpmn-process.bpmn", pair[1])
    not_applicable = _declare_missing(run_dir, set(built)) if declare_missing else []
    return DiagramBuild(built=tuple(built), not_applicable=tuple(not_applicable))

"""Экспорт прогона в бэклог TaskHub.

Зачем. Пайплайн заканчивается спецификацией, а работа живёт в TaskHub.
Экспортёр переводит артефакты прогона в контракт TaskHub (`docs/backlog`):
один markdown-файл на узел, YAML frontmatter с `id/title/type/parent/...`.

Инварианты:

- требования (`BR/FR/NFR/UC`) — узлы `type: requirement`, не работа;
- `T-*` из `plan.json` — `type: task`, WBS — `type: epic`;
- `meta.document_refs` называет артефакт-источник слагом (задача и WBS — `plan`):
  содержимое остаётся в файле прогона, TaskHub хранит ссылку;
- id префиксуются прогоном: `itsf:<run-id>:<ID>`, иначе `T-1` двух прогонов
  склеятся при импорте;
- заметки прогона (вопросы `Q-*`, риски `R-*`, вердикт валидации) пишутся в
  `notes/*.jsonl`, а не узлами: они не должны попадать в очереди и метрики;
- вывод детерминирован (узлы сортируются, в файлах нет абсолютных путей);
- только stdlib: пакет фреймворка не тянет зависимостей.

Формат файла::

    ---
    id: itsf:auto-001:FR-1
    title: "FR-1: ..."
    type: requirement
    parent: itsf:auto-001:BR-1
    ...
    ---

    ## Проблема
    ...

Контракт приёмной стороны — `taskhub.services.backlog_importer`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

#: Артефакт прогона, из которого берётся семейство требований.
REQUIREMENT_FILES: dict[str, str] = {
    "BR": "business-requirements.md",
    "FR": "functional-requirements.md",
    "NFR": "nonfunctional-requirements.md",
    "UC": "use-cases.md",
}

ID_RE = re.compile(r"\b(BR|FR|NFR|UC|AC)-\d+\b")

#: Статусы покрытия из `traceability-matrix.md`.
VALID_REQUIREMENT_STATUSES = frozenset({"draft", "implemented", "verified", "superseded"})

#: `WorkItem.title` — varchar(512); ID и первые слова помещаются с запасом.
MAX_TITLE = 120
#: Полный текст требования держим в meta, но не без предела.
MAX_TEXT = 2000


class ExportError(RuntimeError):
    """Экспорт невозможен: нет каталога прогона или битый план."""


@dataclass
class Node:
    """Один узел бэклога: требование, WBS-контейнер или задача."""

    external_id: str
    title: str
    type: str
    body: str = ""
    parent: str | None = None
    depends_on: list[str] = field(default_factory=list)
    relates_to: list[str] = field(default_factory=list)
    status: str = "backlog"
    priority: str | None = None
    estimate_hours: float | None = None
    acceptance_criteria: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExportReport:
    """Итог экспорта: что записано и что осталось за кадром."""

    run_id: str
    dest: Path
    requirements: int = 0
    tasks: int = 0
    containers: int = 0
    #: Сколько статусов взято из существующих файлов, а не из плана.
    statuses_preserved: int = 0
    files: list[str] = field(default_factory=list)
    #: Прогоны, которые этот экспорт объявляет вытесненными (`meta.supersedes`).
    supersedes: list[str] = field(default_factory=list)
    #: Заметки по видам: `decision`, `insight`, `blocker`.
    notes: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """JSON-представление отчёта для CLI."""
        return {
            "run_id": self.run_id,
            "dest": str(self.dest),
            "requirements": self.requirements,
            "tasks": self.tasks,
            "containers": self.containers,
            "statuses_preserved": self.statuses_preserved,
            "notes": self.notes,
            "files": self.files,
            "supersedes": self.supersedes,
            "warnings": self.warnings,
        }


@dataclass
class NoteRecord:
    """Заметка TaskHub: открытый вопрос, риск или вердикт валидации.

    Заметка — не узел графа: она не попадает в очереди, метрики и EVM. Формат
    записи — контракт `taskhub.services.note_importer.parse_jsonl`: стабильный
    `id` (иначе повторный импорт плодит дубли), плюс поля, которые импортёр
    умеет рендерить в текст.
    """

    external_id: str
    kind: str
    title: str
    fields: dict[str, Any] = field(default_factory=dict)


def _scalar(value: Any) -> str:
    """Render a YAML scalar; strings are always quoted (ids contain `:`)."""

    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{text}"'


def _inline_list(values: list[Any]) -> str:
    return "[" + ", ".join(_scalar(value) for value in values) + "]"


#: `meta`-ключи, которыми владеет трекер, а не план. Повторный экспорт
#: перегенерирует артефакт, но workflow-состояние — не его: иначе рутинный
#: экспорт «оживляет» архив и сбрасывает приоритизацию (урок jobpilot M29).
PRESERVED_META_KEYS = ("rice", "legacy_external_id", "status_applied_at")


@dataclass(frozen=True)
class VerbatimMeta:
    """Значение `meta`, сохранённое как есть: скаляр или вложенные YAML-строки.

    Экспортёр пишет frontmatter только stdlib-средствами, поэтому разбирать
    YAML целиком он не умеет и не должен. Сохранённое значение переносится
    дословно, без потери форматирования.
    """

    value: str | None = None
    lines: tuple[str, ...] = ()


def _frontmatter_lines(text: str) -> list[str]:
    """Вернуть строки frontmatter экспортированного узла (пусто, если его нет)."""

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return lines[1:index]
    return []


def _status_line(block: list[str]) -> str | None:
    """Прочитать `status:` из frontmatter (значение без кавычек)."""

    for line in block:
        if line.startswith("status:"):
            raw = line.split(":", 1)[1].strip().strip('"').strip()
            return raw or None
    return None


def _meta_blocks(block: list[str]) -> dict[str, list[str]]:
    """Разбить `meta:` на ключи и их строки (с отступом на уровень меньше)."""

    children: dict[str, list[str]] = {}
    inside = False
    key: str | None = None
    for line in block:
        if not inside:
            inside = line.rstrip() == "meta:"
            continue
        if not line.startswith("  "):
            break
        inner = line[2:]
        if inner and not inner.startswith(" "):
            key = inner.split(":", 1)[0].strip()
            children[key] = [inner]
        elif key is not None:
            children[key].append(inner)
    return children


def _preserved_state(path: Path) -> tuple[str | None, dict[str, VerbatimMeta]]:
    """Прочитать workflow-часть существующего узла: статус и мета-ключи."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None, {}
    block = _frontmatter_lines(text)
    preserved: dict[str, VerbatimMeta] = {}
    for key, lines in _meta_blocks(block).items():
        if key not in PRESERVED_META_KEYS or not lines:
            continue
        head = lines[0].split(":", 1)[1].strip()
        preserved[key] = (
            VerbatimMeta(value=head)
            if len(lines) == 1 and head
            else VerbatimMeta(lines=tuple(lines[1:]))
        )
    return _status_line(block), preserved


def _with_preserved_state(node: Node, path: Path) -> Node:
    """Вернуть узел с workflow-состоянием, которое уже лежит в файле."""

    status, preserved = _preserved_state(path)
    if status is None and not preserved:
        return node
    meta = dict(node.meta)
    meta.update(preserved)
    return replace(node, status=status or node.status, meta=meta)


def _yaml_lines(data: dict[str, Any], indent: int = 0) -> list[str]:
    """Render a small mapping as YAML lines (nested dicts, inline lists)."""

    prefix = "  " * indent
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, VerbatimMeta):
            if value.value is not None:
                lines.append(f"{prefix}{key}: {value.value}")
            else:
                lines.append(f"{prefix}{key}:")
                lines.extend(f"{prefix}  {line}" for line in value.lines)
        elif isinstance(value, dict):
            lines.append(f"{prefix}{key}:")
            lines.extend(_yaml_lines(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{prefix}{key}: {_inline_list(value)}")
        elif isinstance(value, bool):
            lines.append(f"{prefix}{key}: {'true' if value else 'false'}")
        elif value is None:
            lines.append(f"{prefix}{key}: null")
        else:
            lines.append(f"{prefix}{key}: {_scalar(value)}")
    return lines


def _norm(text: str) -> str:
    # `ё` (U+0451) стоит вне диапазона `а-я` (U+0430–U+044F), поэтому её
    # перечисляем явно: иначе «Критерий приёмки» становится «критерийпримки».
    return re.sub(r"[^0-9a-zа-яё]+", "", text.lower())


def _tables(text: str) -> list[tuple[list[str], list[list[str]]]]:
    """Extract markdown tables as ``(header, rows)`` pairs."""

    lines = text.splitlines()
    tables: list[tuple[list[str], list[list[str]]]] = []
    index = 0
    while index < len(lines):
        if not lines[index].strip().startswith("|"):
            index += 1
            continue
        block: list[str] = []
        while index < len(lines) and lines[index].strip().startswith("|"):
            block.append(lines[index].strip())
            index += 1
        rows = [[cell.strip() for cell in row.strip("|").split("|")] for row in block]
        rows = [row for row in rows if not all(set(cell) <= {"-", ":", " "} for cell in row)]
        if len(rows) >= 2:
            tables.append((rows[0], rows[1:]))
    return tables


def _column(header: list[str], names: tuple[str, ...]) -> int | None:
    normalized = [_norm(cell) for cell in header]
    for name in names:
        if name in normalized:
            return normalized.index(name)
    for position, cell in enumerate(normalized):
        if any(name in cell for name in names):
            return position
    return None


def _cell(row: list[str], position: int | None) -> str:
    if position is None or position >= len(row):
        return ""
    return row[position].strip()


def _ids(cell: str, family: str) -> list[str]:
    return [match.group(0) for match in re.finditer(rf"\b{family}-\d+\b", cell)]


def _first_id(cell: str, family: str) -> str | None:
    found = _ids(cell, family)
    return found[0] if found else None


def _priority(cell: str) -> str | None:
    match = re.search(r"\bP([0-4])\b", cell.upper())
    return f"P{match.group(1)}" if match else None


def _title(raw_id: str, text: str) -> str:
    title = f"{raw_id}: {text}".strip()
    if len(title) <= MAX_TITLE:
        return title
    return title[: MAX_TITLE - 1].rstrip() + "…"


def _node_id(run_id: str, raw_id: str) -> str:
    return f"itsf:{run_id}:{raw_id}"


def _raw_id(external_id: str) -> str:
    return external_id.rsplit(":", 1)[-1]


def _file_name(raw_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", raw_id) + ".md"


def _document_slug(artifact: str) -> str:
    """Slug документа для ``meta.document_refs``: имя артефакта без расширения.

    Slug, а не имя файла: содержимое артефакта остаётся в файле прогона, а
    TaskHub хранит ссылку. Будущая связь `Document ↔ WorkItem` сматчится с
    `Document.slug` (`functional-requirements`) без преобразований.
    """

    return Path(artifact).stem


#: Строка frontmatter с id узла: `id: itsf:<run-id>:<ID>` (кавычки необязательны).
_NODE_ID_LINE_RE = re.compile(r"^id:\s*\"?itsf:([^:\"\n]+):", re.MULTILINE)


def _runs_in_dir(directory: Path) -> set[str]:
    """Идентификаторы прогонов, уже экспортированных в каталог.

    Читается только начало файла: `id` стоит первой строкой frontmatter, а
    полный текст требований для этой проверки не нужен.
    """

    found: set[str] = set()
    if not directory.is_dir():
        return found
    for path in sorted(directory.glob("*.md")):
        try:
            head = path.read_text(encoding="utf-8")[:500]
        except OSError:
            continue
        found.update(_NODE_ID_LINE_RE.findall(head))
    return found


def _acceptance_map(text: str) -> dict[str, str]:
    """Collect ``AC-*`` criteria from any acceptance-criteria table."""

    result: dict[str, str] = {}
    for header, rows in _tables(text):
        id_at = _column(header, ("id", "ид"))
        text_at = _column(
            header, ("критерий", "criterion", "какпроверить", "проверка", "howtocheck")
        )
        if id_at is None or text_at is None:
            continue
        for row in rows:
            ac_id = _first_id(_cell(row, id_at), "AC")
            value = _cell(row, text_at)
            if ac_id and value:
                result[ac_id] = value
    return result


def _status_map(text: str) -> dict[str, str]:
    """Collect coverage statuses (draft/implemented/verified/superseded)."""

    result: dict[str, str] = {}
    for header, rows in _tables(text):
        status_at = _column(header, ("статус", "status", "покрытие", "coverage"))
        if status_at is None:
            continue
        for row in rows:
            status = _norm(_cell(row, status_at))
            if status not in VALID_REQUIREMENT_STATUSES:
                continue
            joined = " | ".join(row)
            for family in ("BR", "FR", "NFR", "UC"):
                for raw_id in _ids(joined, family):
                    result[raw_id] = status
    return result


def parse_requirements(run_dir: Path, run_id: str, report: ExportReport) -> list[Node]:
    """Parse BR/FR/NFR/UC tables into requirement nodes.

    Missing artifacts are skipped; a present artifact without a single row of
    its family is reported — an empty table is a defect, not "no requirements".
    """

    ac_map: dict[str, str] = {}
    status_map: dict[str, str] = {}
    for filename in dict.fromkeys(REQUIREMENT_FILES.values()):
        path = run_dir / filename
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            ac_map.update(_acceptance_map(text))
            status_map.update(_status_map(text))
    matrix = run_dir / "traceability-matrix.md"
    if matrix.is_file():
        status_map.update(_status_map(matrix.read_text(encoding="utf-8")))

    nodes: list[Node] = []
    for family, filename in REQUIREMENT_FILES.items():
        path = run_dir / filename
        if not path.is_file():
            continue
        found = 0
        for header, rows in _tables(path.read_text(encoding="utf-8")):
            id_at = _column(header, ("id", "ид"))
            if id_at is None:
                continue
            text_at = _column(header, ("требование", "requirement", "формулировка", "цель", "goal"))
            source_at = _column(header, ("источник", "source"))
            priority_at = _column(header, ("приоритет", "priority"))
            ac_at = _column(header, ("критерийприёмки", "критерийприемки", "acceptance", "ac"))
            actor_at = _column(header, ("актор", "actor"))
            for row in rows:
                raw_id = _first_id(_cell(row, id_at), family)
                if raw_id is None:
                    continue
                found += 1
                requirement_text = _cell(row, text_at) or raw_id
                ac_refs = _ids(_cell(row, ac_at), "AC")
                # BR ни на что не опирается: его источник — факт или документ, а
                # не другое требование. Для остальных семейств родитель берётся
                # только из явной колонки «Источник» — угаданный родитель был бы
                # утверждением без источника.
                parent = None if family == "BR" else _first_id(_cell(row, source_at), "BR")
                priority = _priority(_cell(row, priority_at))
                meta: dict[str, Any] = {
                    "requirement_kind": family,
                    "requirement_status": status_map.get(raw_id, "draft"),
                    "requirement_text": requirement_text[:MAX_TEXT],
                    "source_artifact": filename,
                    "document_refs": [_document_slug(filename)],
                    "run_id": run_id,
                }
                if priority:
                    meta["priority"] = priority
                if ac_refs:
                    meta["acceptance_criteria_refs"] = ac_refs
                actor = _cell(row, actor_at)
                if actor:
                    meta["actor"] = actor
                criteria = [f"{ac_id}: {ac_map[ac_id]}" for ac_id in ac_refs if ac_id in ac_map]
                nodes.append(
                    Node(
                        external_id=_node_id(run_id, raw_id),
                        title=_title(raw_id, requirement_text),
                        type="requirement",
                        body=requirement_text,
                        parent=_node_id(run_id, parent) if parent else None,
                        priority=priority,
                        acceptance_criteria=criteria,
                        meta=meta,
                    )
                )
        if found == 0:
            report.warnings.append(f"{filename}: требования {family}-* не найдены")
    return nodes


def _priority_from_refs(refs: list[str], priorities: dict[str, str]) -> str | None:
    """Use the strictest priority among the requirements a task closes."""

    found = [priorities[ref] for ref in refs if ref in priorities]
    if not found:
        return None
    return min(found, key=lambda item: int(item[1:]))


#: Идентификатор задачи плана: `T-<number>`.
TASK_ID_RE = re.compile(r"^T-\d+$")
#: Идентификатор WBS-контейнера: `WBS-1`, `WBS-1.2`.
WBS_ID_RE = re.compile(r"^WBS-\d+(?:\.\d+)*$")
#: Кросс-прогонная предпосылка: полный id узла другого прогона
#: (`itsf:<run-id>:<node-id>`). Такая ссылка не проверяется на принадлежность
#: плану — она по определению живёт в другом прогоне; см. `prerequisites`.
PREREQUISITE_RE = re.compile(r"^itsf:[^:\s]+:[A-Za-z]+-\d+$")


def _positive_number(value: Any) -> float | None:
    """Вернуть положительное число или ``None`` (bool числом не считается)."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value > 0 else None


def plan_problems(data: object, known_requirements: set[str] | None = None) -> list[str]:
    """Структурные проблемы `plan.json` — без I/O и без каталога прогона.

    Проверяется только то, что машина может проверить: идентификаторы,
    ссылочная целостность (`depends_on`, `wbs_ref`, `critical_path`,
    `requirement_refs`, `prerequisites`) и корректность оценки, если она
    указана. Зрелость задачи (owner, story points, наличие оценки, DoR/DoD) —
    предмет роли и человека, а не гейта формата: план без трудозатрат —
    законный результат, если оценка осталась допущением (в прогонах v0.3 её
    не было).

    `depends_on` — строго внутриплановые ссылки. Кросс-прогонная зависимость
    объявляется в `prerequisites` полным id (`itsf:<run>:<id>`): она не
    участвует в проверке «задача вне плана», иначе инкрементальный прогон
    не смог бы опереться на уже принятый план.

    Args:
        data: Разобранный JSON плана.
        known_requirements: Известные `BR/FR/NFR/UC` прогона; ``None`` —
            кросс-проверка ссылок не выполняется (шаблон, отдельный план).

    Returns:
        Список проблем; пустой список означает, что план согласован.
    """

    if not isinstance(data, dict):
        return ["ожидался объект с ключами tasks и planning"]

    problems: list[str] = []
    raw_planning = data.get("planning")
    planning: dict[str, Any] = raw_planning if isinstance(raw_planning, dict) else {}
    if not planning:
        problems.append("блок planning обязателен: без WBS задачу некуда положить")

    raw_wbs = planning.get("wbs")
    wbs_entries: list[Any] = raw_wbs if isinstance(raw_wbs, list) else []
    if not wbs_entries:
        problems.append("planning.wbs пуст: WBS строится до декомпозиции задач")
    wbs_ids: set[str] = set()
    for index, entry in enumerate(wbs_entries):
        if not isinstance(entry, dict):
            problems.append(f"planning.wbs[{index}]: ожидался объект")
            continue
        wbs_id = str(entry.get("id") or "").strip()
        if not WBS_ID_RE.match(wbs_id):
            problems.append(f"planning.wbs[{index}]: id '{wbs_id}' не в формате WBS-<n>[.<m>]")
            continue
        if wbs_id in wbs_ids:
            problems.append(f"{wbs_id}: дубликат в planning.wbs")
        wbs_ids.add(wbs_id)
        if not str(entry.get("name") or "").strip():
            problems.append(f"{wbs_id}: пустое имя в planning.wbs")
    for entry in wbs_entries:
        if not isinstance(entry, dict):
            continue
        wbs_id = str(entry.get("id") or "").strip()
        parent = str(entry.get("parent") or "").strip()
        if parent and parent not in wbs_ids:
            problems.append(f"{wbs_id}: parent '{parent}' не объявлен в planning.wbs")

    raw_tasks = data.get("tasks")
    tasks: list[Any] = raw_tasks if isinstance(raw_tasks, list) else []
    if not tasks:
        problems.append("список tasks пуст: план не содержит работы")
    task_ids: set[str] = set()
    for index, entry in enumerate(tasks):
        if not isinstance(entry, dict):
            problems.append(f"tasks[{index}]: ожидался объект")
            continue
        task_id = str(entry.get("id") or "").strip()
        if not TASK_ID_RE.match(task_id):
            problems.append(f"tasks[{index}]: id '{task_id}' не в формате T-<n>")
            continue
        if task_id in task_ids:
            problems.append(f"{task_id}: дубликат id в tasks")
        task_ids.add(task_id)
        if not str(entry.get("title") or "").strip():
            problems.append(f"{task_id}: пустой title")
        if "estimate_hours" in entry and _positive_number(entry.get("estimate_hours")) is None:
            problems.append(f"{task_id}: estimate_hours должен быть положительным числом")
        # required_role / work_type — ответ на «какие роли нужны под требование».
        # Поле условное: старый план без него законен, но если объявлено — не пустое.
        if "required_role" in entry and not str(entry.get("required_role") or "").strip():
            problems.append(f"{task_id}: required_role указан, но пуст")
        if "work_type" in entry and not str(entry.get("work_type") or "").strip():
            problems.append(f"{task_id}: work_type указан, но пуст")
        raw_refs = entry.get("requirement_refs")
        if raw_refs is not None and not isinstance(raw_refs, list):
            problems.append(f"{task_id}: requirement_refs должен быть списком")
        refs = [str(ref).strip() for ref in raw_refs] if isinstance(raw_refs, list) else []
        if known_requirements is not None:
            unknown_refs = [ref for ref in refs if ref not in known_requirements]
            if unknown_refs:
                problems.append(
                    f"{task_id}: requirement_refs не найдены в артефактах: "
                    f"{', '.join(unknown_refs)}"
                )
        wbs_ref = str(entry.get("wbs_ref") or "").strip()
        if wbs_ref and wbs_ref not in wbs_ids:
            problems.append(f"{task_id}: wbs_ref '{wbs_ref}' не объявлен в planning.wbs")
        raw_deps = entry.get("depends_on")
        if raw_deps is not None and not isinstance(raw_deps, list):
            problems.append(f"{task_id}: depends_on должен быть списком")
        if isinstance(raw_deps, list) and task_id in [str(dep).strip() for dep in raw_deps]:
            problems.append(f"{task_id}: depends_on ссылается на себя")
        rice = entry.get("rice")
        if rice is not None:
            if not isinstance(rice, dict):
                problems.append(f"{task_id}: rice должен быть объектом R/I/C")
            else:
                for rice_key in ("R", "I", "C"):
                    if _positive_number(rice.get(rice_key)) is None:
                        problems.append(
                            f"{task_id}: rice.{rice_key} должен быть положительным числом"
                        )
        raw_prereqs = entry.get("prerequisites")
        if raw_prereqs is not None and not isinstance(raw_prereqs, list):
            problems.append(f"{task_id}: prerequisites должен быть списком")
        if isinstance(raw_prereqs, list):
            seen_prereqs: set[str] = set()
            for raw_prereq in raw_prereqs:
                prereq = str(raw_prereq).strip()
                if not PREREQUISITE_RE.match(prereq):
                    problems.append(
                        f"{task_id}: prerequisites '{prereq}' не в формате "
                        "itsf:<run>:<id>"
                    )
                    continue
                if prereq in seen_prereqs:
                    problems.append(f"{task_id}: prerequisites дубликат '{prereq}'")
                seen_prereqs.add(prereq)

    # Зависимость может быть объявлена до самой задачи, поэтому проверяем после.
    for entry in tasks:
        if not isinstance(entry, dict):
            continue
        task_id = str(entry.get("id") or "").strip()
        raw_deps = entry.get("depends_on")
        deps = [str(dep).strip() for dep in raw_deps] if isinstance(raw_deps, list) else []
        unknown_deps = [dep for dep in deps if dep not in task_ids]
        if unknown_deps:
            problems.append(
                f"{task_id}: depends_on ссылается на задачи вне плана: {', '.join(unknown_deps)}"
            )

    raw_critical = planning.get("critical_path")
    if raw_critical is not None and not isinstance(raw_critical, list):
        problems.append("planning.critical_path должен быть списком id задач")
    elif isinstance(raw_critical, list):
        unknown_critical = [
            str(item).strip() for item in raw_critical if str(item).strip() not in task_ids
        ]
        if unknown_critical:
            problems.append(
                "planning.critical_path ссылается на задачи вне плана: "
                + ", ".join(unknown_critical)
            )
    return problems


def parse_plan(
    plan_path: Path,
    run_id: str,
    report: ExportReport,
    priorities: dict[str, str],
    requirement_ids: set[str],
) -> list[Node]:
    """Parse ``plan.json`` into WBS containers (epics) and tasks."""

    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ExportError(f"plan.json повреждён: {plan_path}: {error}") from error
    if not isinstance(data, dict):
        raise ExportError(f"plan.json должен быть объектом: {plan_path}")

    # Правила те же, что у гейта (`scripts/check_run.py`): экспорт только
    # предупреждает, блокирует гейт. Одна реализация — дрейфа не будет.
    found = plan_problems(data, requirement_ids)
    report.warnings.extend(f"plan.json: {problem}" for problem in found)

    raw_planning = data.get("planning")
    planning: dict[str, Any] = raw_planning if isinstance(raw_planning, dict) else {}
    raw_wbs = planning.get("wbs")
    wbs_entries: list[Any] = raw_wbs if isinstance(raw_wbs, list) else []
    raw_tasks = data.get("tasks")
    task_entries: list[Any] = raw_tasks if isinstance(raw_tasks, list) else []
    critical_raw = planning.get("critical_path")
    critical = {str(item) for item in critical_raw} if isinstance(critical_raw, list) else set()

    nodes: list[Node] = []
    wbs_ids: set[str] = set()
    for entry in wbs_entries:
        if not isinstance(entry, dict):
            continue
        raw_id = str(entry.get("id") or "").strip()
        if not raw_id:
            continue
        wbs_ids.add(raw_id)
        parent_raw = str(entry.get("parent") or "").strip()
        nodes.append(
            Node(
                external_id=_node_id(run_id, raw_id),
                title=_title(raw_id, str(entry.get("name") or raw_id)),
                type="epic",
                body=f"WBS-контейнер плана: {entry.get('name') or raw_id}.",
                parent=_node_id(run_id, parent_raw) if parent_raw else None,
                meta={
                    "wbs_ref": raw_id,
                    "wbs_level": entry.get("level"),
                    "source_artifact": "plan.json",
                    "document_refs": ["plan"],
                    "run_id": run_id,
                },
            )
        )

    for entry in task_entries:
        if not isinstance(entry, dict):
            continue
        raw_id = str(entry.get("id") or "").strip()
        if not raw_id:
            continue
        refs_raw = entry.get("requirement_refs")
        refs = (
            [str(ref).strip() for ref in refs_raw if str(ref).strip()]
            if isinstance(refs_raw, list)
            else []
        )
        known_refs = [ref for ref in refs if ref in requirement_ids]
        deps_raw = entry.get("depends_on")
        deps = [str(item).strip() for item in deps_raw] if isinstance(deps_raw, list) else []
        wbs_ref = str(entry.get("wbs_ref") or "").strip()
        dod_raw = entry.get("dod")
        dod = [str(item) for item in dod_raw] if isinstance(dod_raw, list) else []
        estimate = entry.get("estimate_hours")
        meta: dict[str, Any] = {
            "requirement_refs": refs,
            "source_artifact": "plan.json",
            "document_refs": ["plan"],
            "run_id": run_id,
        }
        for key in ("wbs_ref", "story_points", "buffer_percent", "owner", "dor", "rice"):
            if entry.get(key) is not None:
                meta[key] = entry[key]
        #: Кросс-прогонные предпосылки уходят в `meta` как есть: импортёр
        #: резолвит их по `meta.external_id` узлов других прогонов проекта.
        prereqs_raw = entry.get("prerequisites")
        if isinstance(prereqs_raw, list):
            prereqs = [
                str(item).strip()
                for item in prereqs_raw
                if PREREQUISITE_RE.match(str(item).strip())
            ]
            if prereqs:
                meta["prerequisites"] = prereqs
        if entry.get("is_critical_path") or raw_id in critical:
            meta["is_critical_path"] = True
        if dod:
            meta["dod"] = dod
        refs_line = ", ".join(refs) if refs else "—"
        nodes.append(
            Node(
                external_id=_node_id(run_id, raw_id),
                title=_title(raw_id, str(entry.get("title") or raw_id)),
                type="task",
                body=f"Закрывает: {refs_line}. WBS: {wbs_ref or '—'}.",
                parent=_node_id(run_id, wbs_ref) if wbs_ref in wbs_ids else None,
                depends_on=[_node_id(run_id, item) for item in deps],
                relates_to=[_node_id(run_id, ref) for ref in known_refs],
                priority=_priority_from_refs(known_refs, priorities) or "P2",
                estimate_hours=(float(estimate) if isinstance(estimate, (int, float)) else None),
                acceptance_criteria=dod,
                meta=meta,
            )
        )
    return nodes


# ------------------------------------------------------------------- notes
#: Файл заметок на вид. Имя файла — часть контракта: `note_importer._kind_for_name`
#: выводит вид из имени (`decisions` → decision, `findings` → insight), а для
#: `blockers` вид задаётся в `sources.yaml` явно.
NOTE_FILES: dict[str, str] = {
    "decision": "decisions.jsonl",
    "insight": "findings.jsonl",
    "blocker": "blockers.jsonl",
}

QUESTION_ID_RE = re.compile(r"^Q-\d+$")
RISK_ID_RE = re.compile(r"^R-\d+$")
#: Ссылка на узел прогона: задача или требование. AC узлами не экспортируются.
NODE_REF_RE = re.compile(r"\b(?:T|BR|FR|NFR|UC)-\d+\b")
MAX_NOTE_FIELD = 1000


def _note_id(run_id: str, raw_id: str) -> str:
    return f"itsf:{run_id}:{raw_id}"


def _row_id(row: Sequence[str], pattern: re.Pattern[str]) -> str | None:
    """Идентификатор строки ищется в ячейках, а не в шапке.

    Шапки реестров разные (`#`, `ID`, `№`), а сам идентификатор — всегда
    значение вида `Q-1`, поэтому надёжнее искать его в строке.
    """
    for cell in row:
        if pattern.match(cell.strip()):
            return cell.strip()
    return None


def _node_refs(texts: Sequence[str], run_id: str) -> list[str]:
    """Узлы прогона, упомянутые в строке: так заметка находит свою задачу."""
    found: list[str] = []
    for text in texts:
        for match in NODE_REF_RE.finditer(text):
            node = _node_id(run_id, match.group(0))
            if node not in found:
                found.append(node)
    return found


def _bucket_for_status(status: str) -> str:
    """Статус вопроса → вид заметки.

    Закрытый вопрос — это решение (его больше не переспрашивают), допущение —
    находка (временный ответ), всё остальное (включая «открыт») — блокер.
    """
    normalized = _norm(status)
    if normalized.startswith("закрыт"):
        return "decision"
    if "допущен" in normalized:
        return "insight"
    return "blocker"


def parse_questions(run_dir: Path, run_id: str, report: ExportReport) -> list[NoteRecord]:
    """Открытые вопросы ``Q-*`` → заметки прогона."""

    path = run_dir / "open-questions.md"
    if not path.is_file():
        return []
    records: list[NoteRecord] = []
    for header, rows in _tables(path.read_text(encoding="utf-8")):
        question_at = _column(header, ("вопрос", "question"))
        status_at = _column(header, ("статус", "status"))
        why_at = _column(header, ("почему", "why"))
        owner_at = _column(header, ("кто", "owner", "ответственный"))
        topic_at = _column(header, ("тема", "topic"))
        answer_at = _column(header, ("источникответа", "источник"))
        updated_at = _column(header, ("чтообновлено", "обновлено"))
        assumption_at = _column(header, ("принятое",))
        for row in rows:
            raw_id = _row_id(row, QUESTION_ID_RE)
            if raw_id is None:
                continue
            question = _cell(row, question_at)
            topic = _cell(row, topic_at)
            reason = _cell(row, why_at)
            updated = _cell(row, updated_at)
            assumption = _cell(row, assumption_at)
            status = _cell(row, status_at) or "не указан"
            bucket = _bucket_for_status(status)
            fields: dict[str, Any] = {"context": question[:MAX_NOTE_FIELD], "status": status}
            if reason:
                fields["reason"] = reason[:MAX_NOTE_FIELD]
            owner = _cell(row, owner_at)
            if owner:
                fields["owner"] = owner[:MAX_NOTE_FIELD]
            answer = _cell(row, answer_at)
            if answer or updated:
                fields["decision"] = (
                    f"Источник ответа: {answer or '—'}; обновлено: {updated or '—'}"
                )[:MAX_NOTE_FIELD]
            if assumption:
                fields["note"] = f"Допущение: {assumption}"[:MAX_NOTE_FIELD]
            elif bucket == "insight":
                # В реестрах прогонов допущение часто записано прямо в статусе
                # («допущение: B2C, РФ») — отдельной колонки для него нет.
                after_colon = status.partition(":")[2].strip()
                if after_colon:
                    fields["note"] = f"Допущение: {after_colon}"[:MAX_NOTE_FIELD]
            elif bucket == "decision":
                # То же у закрытых вопросов: в chat-прогонах ответа нет ни в
                # «Источнике ответа», ни в «Что обновлено» — он в статусе.
                after_colon = status.partition(":")[2].strip()
                if after_colon:
                    fields["decision"] = f"Ответ: {after_colon}"[:MAX_NOTE_FIELD]
            tickets = _node_refs((question, reason, updated, assumption), run_id)
            if tickets:
                fields["tickets"] = tickets
            records.append(
                NoteRecord(
                    external_id=_note_id(run_id, raw_id),
                    kind=bucket,
                    title=_title(raw_id, topic or question or "вопрос"),
                    fields=fields,
                )
            )
    return records


FAMILY_ORDER: dict[str, int] = {"BR": 0, "FR": 1, "NFR": 2, "UC": 3}
TYPE_ORDER: dict[str, int] = {"requirement": 0, "epic": 1, "task": 2}


def parse_risks(run_dir: Path, run_id: str, report: ExportReport) -> list[NoteRecord]:
    """Риски ``R-*`` → находки: они информируют, но работой не являются."""

    path = run_dir / "risk-register.md"
    if not path.is_file():
        return []
    records: list[NoteRecord] = []
    for header, rows in _tables(path.read_text(encoding="utf-8")):
        risk_at = _column(header, ("риск",))
        likelihood_at = _column(header, ("likelihood", "вероятность"))
        impact_at = _column(header, ("impact", "влияние"))
        level_at = _column(header, ("risk",))
        owner_at = _column(header, ("владелец", "owner"))
        mitigation_at = _column(header, ("мераконтроля", "мерыконтроля", "контроль", "mitigation"))
        for row in rows:
            raw_id = _row_id(row, RISK_ID_RE)
            if raw_id is None:
                continue
            risk = _cell(row, risk_at)
            owner = _cell(row, owner_at)
            mitigation = _cell(row, mitigation_at)
            details = [
                f"likelihood={_cell(row, likelihood_at) or '—'}",
                f"impact={_cell(row, impact_at) or '—'}",
            ]
            if owner:
                details.append(f"владелец: {owner}")
            if mitigation:
                details.append(f"мера: {mitigation}")
            fields: dict[str, Any] = {
                "reason": "; ".join(details)[:MAX_NOTE_FIELD],
                "status": _cell(row, level_at) or "не указан",
            }
            if risk:
                fields["note"] = risk[:MAX_NOTE_FIELD]
            tickets = _node_refs((risk, mitigation), run_id)
            if tickets:
                fields["tickets"] = tickets
            records.append(
                NoteRecord(
                    external_id=_note_id(run_id, raw_id),
                    kind="insight",
                    title=_title(raw_id, risk or "риск"),
                    fields=fields,
                )
            )
    return records


def _section_lines(text: str, names: tuple[str, ...]) -> list[str]:
    """Непустые строки раздела, чей заголовок содержит одно из имён."""

    collected: list[str] = []
    active = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            active = any(name in _norm(stripped.lstrip("#")) for name in names)
            continue
        if active and stripped:
            collected.append(stripped)
    return collected


def _summary_counts(lines: Sequence[str]) -> dict[str, int]:
    """Числа из «Итога» валидации.

    Подписи различаются между прогонами («Подтверждено»,
    «Подтверждено (дословный источник)», «Нет данных (утверждение отклонено)»),
    поэтому ключ определяется по корню слова, а не по точной строке.
    """

    counts: dict[str, int] = {}
    for line in lines:
        cleaned = line.lstrip("-* ").replace("*", "")
        label, separator, value = cleaned.partition(":")
        if not separator:
            continue
        number = re.search(r"\d+", value)
        if number is None:
            continue
        key = _norm(label)
        if "подтвержд" in key:
            counts["confirmed"] = int(number.group(0))
        elif "допущен" in key:
            counts["assumptions"] = int(number.group(0))
        elif "данн" in key or "проверк" in key or "отклон" in key:
            counts["unverified"] = int(number.group(0))
    return counts


def parse_validation(run_dir: Path, run_id: str, report: ExportReport) -> list[NoteRecord]:
    """«Итог» валидации → одна заметка-вердикт.

    Вердикт не выдумывается: берутся числа из артефакта и следующий шаг из
    раздела «Следующий шаг для человека». Если «Итога» нет — это дефект
    артефакта: он попадает в предупреждения, а не в немой пропуск.
    """

    path = run_dir / "validation-report.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    summary = _section_lines(text, ("итог", "summary"))
    if not summary:
        report.warnings.append(
            "validation-report.md: раздел «Итог» не найден — вердикт не экспортирован"
        )
        return []
    counts = _summary_counts(summary)
    parts: list[str] = []
    if "confirmed" in counts:
        parts.append(f"подтверждено {counts['confirmed']}")
    if "assumptions" in counts:
        parts.append(f"допущений {counts['assumptions']}")
    if "unverified" in counts:
        parts.append(f"без данных {counts['unverified']}")
    if not counts:
        status = "unknown"
    elif counts.get("unverified") == 0:
        status = "ok"
    else:
        status = "needs_review"
    fields: dict[str, Any] = {
        "decision": "Итог: " + "; ".join(item.lstrip("-* ") for item in summary)[:MAX_NOTE_FIELD],
        "status": status,
    }
    next_steps = _section_lines(text, ("следующийшаг", "nextstep"))
    if next_steps:
        fields["note"] = (
            "Дальше: " + " ".join(item.lstrip("-* ") for item in next_steps)
        )[:MAX_NOTE_FIELD]
    title = f"Валидация {run_id}: {', '.join(parts) if parts else 'итог не разобран'}"
    if len(title) > MAX_TITLE:
        title = title[: MAX_TITLE - 1].rstrip() + "…"
    return [
        NoteRecord(
            external_id=_note_id(run_id, "validation"),
            kind="decision",
            title=title,
            fields=fields,
        )
    ]


def render_note(record: NoteRecord) -> str:
    """Строка JSONL для импортёра заметок (стабильный порядок ключей)."""

    data: dict[str, Any] = {"id": record.external_id, "title": record.title}
    data.update({key: value for key, value in record.fields.items() if value})
    return json.dumps(data, ensure_ascii=False)


#: Форматы вывода. `md` — контракт `docs/backlog` (frontmatter), `json` — данные
#: для внешнего импортёра, `ai-tasks` — старый формат `ai/tasks` с bold-полями.
OUTPUT_FORMATS: tuple[str, ...] = ("md", "json", "ai-tasks")


def node_to_dict(node: Node) -> dict[str, Any]:
    """Узел как словарь — транспорт для внешнего импортёра.

    Ключи те же, что во frontmatter, и в том же порядке: две формы одного
    контракта не должны расходиться.
    """

    data: dict[str, Any] = {
        "id": node.external_id,
        "title": node.title,
        "type": node.type,
        "status": node.status,
    }
    if node.parent:
        data["parent"] = node.parent
    if node.priority:
        data["priority"] = node.priority
    if node.estimate_hours is not None:
        data["estimate_hours"] = node.estimate_hours
    if node.depends_on:
        data["depends_on"] = node.depends_on
    if node.relates_to:
        data["relates_to"] = node.relates_to
    if node.acceptance_criteria:
        data["acceptance_criteria"] = node.acceptance_criteria
    if node.meta:
        data["meta"] = node.meta
    return data


def render_ai_task(node: Node) -> str:
    """Узел в формате `ai/tasks` (контракт `parse_ai_task_file`).

    Формат беднее контракта `docs/backlog`: он знает заголовок, bold-поля,
    `Problem`, `Критерии приёмки` и RICE. Тип узла, родитель, `relates_to` и
    `meta` не представимы — поэтому в этот формат попадают только задачи.
    """

    lines = [f"# {node.title}", ""]
    lines.append(f"- **Status**: {node.status}")
    if node.priority:
        lines.append(f"- **Priority**: {node.priority}")
    if node.depends_on:
        depends = ", ".join(_raw_id(item) for item in node.depends_on)
        lines.append(f"- **Depends on**: {depends}")
    lines.extend(["", "## Problem", "", node.body.strip() or node.title, ""])
    if node.acceptance_criteria:
        lines.extend(["## Критерии приёмки", ""])
        lines.extend(f"- [ ] {item}" for item in node.acceptance_criteria)
        lines.append("")
    if node.estimate_hours is not None:
        lines.extend(["## RICE", "", f"- Effort: {node.estimate_hours:g} h", ""])
    return "\n".join(lines)


def _write_json(
    target: Path,
    run_id: str,
    declared: Sequence[str],
    nodes: list[Node],
    notes: list[NoteRecord],
    report: ExportReport,
    dry_run: bool,
) -> ExportReport:
    """Один файл `taskhub.json`: узлы и заметки для внешнего импортёра."""

    payload: dict[str, Any] = {
        "run_id": run_id,
        "supersedes": list(declared),
        "nodes": [node_to_dict(node) for node in nodes],
        "notes": [json.loads(render_note(record)) for record in notes],
    }
    kinds = sorted({record.kind for record in notes})
    report.notes = {kind: sum(1 for record in notes if record.kind == kind) for kind in kinds}
    report.files.append("taskhub.json")
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
        (target / "taskhub.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report


def _write_ai_tasks(
    target: Path,
    nodes: list[Node],
    notes: list[NoteRecord],
    report: ExportReport,
    dry_run: bool,
) -> ExportReport:
    """Задачи в формате `ai/tasks`; требования и WBS в него не помещаются."""

    tasks = [node for node in nodes if node.type == "task"]
    skipped = len(nodes) - len(tasks)
    if skipped:
        report.warnings.append(
            f"ai-tasks: {skipped} узл(ов) без T-* (требования, WBS) не представимы в формате"
        )
    if notes:
        report.warnings.append("ai-tasks: заметки не экспортируются — формат их не знает")
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
    for node in tasks:
        name = _file_name(_raw_id(node.external_id))
        report.files.append(name)
        if not dry_run:
            (target / name).write_text(render_ai_task(node), encoding="utf-8")
    return report


def _sort_key(node: Node) -> tuple[int, int, int, str]:
    raw = _raw_id(node.external_id)
    family, _, number = raw.partition("-")
    return (
        TYPE_ORDER.get(node.type, 9),
        FAMILY_ORDER.get(family, 9),
        int(number) if number.isdigit() else 0,
        raw,
    )


def render_node(node: Node, run_id: str) -> str:
    """Render one node as a TaskHub-compatible markdown file."""

    front: dict[str, Any] = {
        "id": node.external_id,
        "title": node.title,
        "type": node.type,
    }
    if node.parent:
        front["parent"] = node.parent
    front["status"] = node.status
    if node.priority:
        front["priority"] = node.priority
    if node.estimate_hours is not None:
        front["effort"] = node.estimate_hours
        front["unit"] = "hours"
    if node.depends_on:
        front["depends_on"] = node.depends_on
    if node.relates_to:
        front["relates_to"] = node.relates_to
    front["tags"] = ["itsf", run_id]
    if node.acceptance_criteria:
        front["acceptance_criteria"] = node.acceptance_criteria
    if node.meta:
        front["meta"] = node.meta
    body = node.body.strip() or node.title
    lines = ["---", *_yaml_lines(front), "---", "", "## Проблема", "", body, ""]
    return "\n".join(lines)


def _jsonl_note_id(line: str) -> str | None:
    """Вернуть `id` записи JSONL (None, если строку не разобрать)."""

    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("id")
    return str(value) if value else None


def _merge_note_lines(path: Path, rendered: list[str]) -> list[str]:
    """Сохранить записи, которых нет в плане (ADR и находки пишет человек).

    Экспортёр умеет перегенерировать только то, что выводит из артефактов
    прогона (вопросы, риски, вердикт валидации). Остальные записи в файле
    добавлены руками — рутинный экспорт не имеет права их удалять.
    """

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return rendered
    known = {_jsonl_note_id(line) for line in rendered}
    kept = [
        line for line in text.splitlines() if line.strip() and _jsonl_note_id(line) not in known
    ]
    merged = [*kept, *rendered]
    return sorted(merged, key=lambda line: (_jsonl_note_id(line) or "", line))


def _render_backlog_mirror(run_id: str, nodes: Sequence[Node], notes: Sequence[object]) -> str:
    """Собрать `BACKLOG.md` — человекочитаемое зеркало экспорта (не узлы).

    Args:
        run_id: Идентификатор прогона.
        nodes: Узлы бэклога (уже отсортированы).
        notes: Заметки экспорта (используется только их число).

    Returns:
        Markdown-текст зеркала.
    """

    def cell(value: object) -> str:
        return str(value or "").replace("|", "\\|").replace("\n", " ").strip()

    lines = [
        f"# BACKLOG — экспорт `{run_id}` (зеркало)",
        "",
        "> Зеркало для чтения; канон статусов — TaskHub. Не является узлами импорта.",
        "",
        "| ID | Тип | Приоритет | Статус | Заголовок |",
        "|---|---|---|---|---|",
    ]
    for node in nodes:
        lines.append(
            f"| {cell(node.external_id)} | {cell(node.type)} "
            f"| {cell(node.priority)} | {cell(node.status)} | {cell(node.title)} |"
        )
    if notes:
        lines.extend(["", f"> Заметок: {len(notes)} (см. `notes/`)."])
    lines.append("")
    return "\n".join(lines)


def export_taskhub(
    run: Path,
    *,
    dest: Path | None = None,
    plan: Path | None = None,
    run_id: str | None = None,
    supersedes: Sequence[str] = (),
    reset_status: bool = False,
    dry_run: bool = False,
    output_format: str = "md",
    backlog_mirror: bool = False,
) -> ExportReport:
    """Write the run's requirements (and plan, when present) as a TaskHub backlog.

    Args:
        run: Каталог прогона, например ``output/auto-001``.
        dest: Каталог назначения; по умолчанию ``<run>/taskhub``. Для импорта
            в проект TaskHub это обычно ``<project>/docs/backlog/itsf-<run>``.
        plan: Путь к ``plan.json``; по умолчанию ``<run>/plan.json``.
        run_id: Префикс идентификаторов; по умолчанию имя каталога прогона.
        supersedes: Прогоны, которые этот экспорт вытесняет. Намерение
            записывается в ``meta.supersedes`` каждого узла: импортёр TaskHub
            архивирует указанные прогоны, а не угадывает по ``run_id``.
        reset_status: Сбросить статус и workflow-мету (`rice`,
            `legacy_external_id`) по плану. По умолчанию они берутся из
            существующего файла: экспорт перегенерирует артефакт, но не
            отменяет архив и не сбрасывает приоритизацию трекера.
        dry_run: Ничего не писать, только вернуть отчёт.
        output_format: ``md`` — контракт `docs/backlog` (frontmatter, по файлу на
            узел), ``json`` — один `taskhub.json` для внешнего импортёра,
            ``ai-tasks`` — только задачи в формате `ai/tasks`.
        backlog_mirror: В формате ``md`` дополнительно писать `BACKLOG.md` —
            человекочитаемое зеркало узлов (не узлы импорта).

    Returns:
        Отчёт: сколько узлов каждого типа записано и что осталось за кадром.

    Raises:
        ExportError: Каталог прогона не найден или ``plan.json`` повреждён.
    """

    run_dir = run.expanduser()
    if not run_dir.is_dir():
        raise ExportError(f"каталог прогона не найден: {run_dir}")
    if output_format not in OUTPUT_FORMATS:
        raise ExportError(
            f"неизвестный формат '{output_format}': допустимы {', '.join(OUTPUT_FORMATS)}"
        )
    resolved = (run_id or run_dir.name).strip()
    if not resolved:
        raise ExportError("не удалось определить run-id: передайте --run-id")
    target = dest.expanduser() if dest is not None else run_dir / "taskhub"
    report = ExportReport(run_id=resolved, dest=target)
    declared: list[str] = []
    for value in supersedes:
        cleaned = str(value).strip()
        if cleaned == resolved:
            report.warnings.append(f"--supersedes {resolved}: текущий прогон себя не вытесняет")
            continue
        if cleaned and cleaned not in declared:
            declared.append(cleaned)
    report.supersedes = declared

    nodes = parse_requirements(run_dir, resolved, report)
    requirement_ids = {_raw_id(node.external_id) for node in nodes}
    priorities = {
        _raw_id(node.external_id): node.priority for node in nodes if node.priority is not None
    }

    plan_path = plan.expanduser() if plan is not None else run_dir / "plan.json"
    if plan_path.is_file():
        nodes.extend(parse_plan(plan_path, resolved, report, priorities, requirement_ids))
    else:
        report.warnings.append(
            f"{plan_path} не найден: экспортированы только требования (без T-* и WBS)"
        )

    # Заметки — не узлы графа: они не попадают в очереди и метрики, но несут
    # решения, открытые вопросы, риски и вердикт валидации. Порядок
    # детерминирован, иначе повторный экспорт даёт другие байты.
    notes = [
        *parse_questions(run_dir, resolved, report),
        *parse_risks(run_dir, resolved, report),
        *parse_validation(run_dir, resolved, report),
    ]
    notes.sort(key=lambda record: record.external_id)

    # Переиспользованный каталог — самая частая причина «бэклог пухнет»: старый
    # прогон остаётся в той же папке и импортируется снова.
    stale = sorted(_runs_in_dir(target) - {resolved, *declared})
    if stale:
        report.warnings.append(
            f"{target}: уже содержит прогон(ы) {', '.join(stale)} — "
            "передайте --supersedes <run-id>, иначе бэклог будет расти"
        )
    for node in nodes:
        if declared:
            node.meta["supersedes"] = list(declared)

    report.requirements = sum(1 for node in nodes if node.type == "requirement")
    report.containers = sum(1 for node in nodes if node.type == "epic")
    report.tasks = sum(1 for node in nodes if node.type == "task")

    nodes.sort(key=_sort_key)
    if output_format == "json":
        return _write_json(target, resolved, declared, nodes, notes, report, dry_run)
    if output_format == "ai-tasks":
        return _write_ai_tasks(target, nodes, notes, report, dry_run)

    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
    for node in nodes:
        name = _file_name(_raw_id(node.external_id))
        report.files.append(name)
        if not dry_run:
            path = target / name
            if not reset_status:
                planned_status = node.status
                node = _with_preserved_state(node, path)
                if node.status != planned_status:
                    report.statuses_preserved += 1
            path.write_text(render_node(node, resolved), encoding="utf-8")

    for kind, filename in NOTE_FILES.items():
        records = [record for record in notes if record.kind == kind]
        if not records:
            continue
        report.notes[kind] = len(records)
        report.files.append(f"notes/{filename}")
        if not dry_run:
            notes_dir = target / "notes"
            notes_dir.mkdir(parents=True, exist_ok=True)
            path = notes_dir / filename
            rendered = [render_note(record) for record in records]
            lines = _merge_note_lines(path, rendered)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if backlog_mirror:
        report.files.append("BACKLOG.md")
        if not dry_run:
            mirror = _render_backlog_mirror(resolved, nodes, notes)
            (target / "BACKLOG.md").write_text(mirror, encoding="utf-8")
    return report

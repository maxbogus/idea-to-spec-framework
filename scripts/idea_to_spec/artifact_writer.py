"""Сборщик артефактов: ответы ролей → файлы прогона.

Зачем. До этого места связь «роль ответила → файл прогона заполнен» была
только ручной: агент писал артефакты сам, и ничто не проверяло, что колонки
таблицы совпадают с шаблоном. Сборщик закрывает этот разрыв и делает прогон
воспроизводимым: те же ответы ролей дают те же файлы.

Правила (из `prompts/artifact-contract.yaml` — источника правды):

- колонки таблицы берутся из шаблона, а не из ответа роли: отвечает роль за
  содержание, формат таблицы задаёт шаблон;
- значения берутся по путям контракта; если путь не разрешился — ячейка
  остаётся пустой, и это дефект ответа роли, а не повод выдумать данные
  («факт без источника — не факт»);
- матрица трассировки — производная: она собирается из требований и плана,
  а не пишется ролью (правило «диаграмма — производная»);
- файл, который уже есть, не перезаписывается: как в `scaffold-run.sh`,
  история прогона не переписывается;
- вывод детерминирован: порядок строк — по идентификатору.

Запуск из кода: `write_run(run_dir, answers)`. Роли в `answers` — по именам из
`prompts/schemas.yaml` (`business-analyst`, `system-analyst`, ...).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.recipes import RECIPE_ROLE_SOURCES

#: Контракт артефактов.
CONTRACT_PATH = Path("prompts") / "artifact-contract.yaml"

#: Каталог шаблонов.
TEMPLATES_DIR = Path("templates")

#: Разделы скоупа: подпись в шаблоне → ключ в `scope.prioritization`.
SCOPE_SECTIONS: tuple[tuple[str, str], ...] = (
    ("Must have (MVP)", "must_have"),
    ("Should have", "should_have"),
    ("Could have", "could_have"),
    ("Won't have (сейчас)", "wont_have"),
)

#: Шкала риска: Likelihood × Impact.
RISK_SCALE: dict[str, int] = {"low": 1, "med": 2, "medium": 2, "high": 3}

#: Название риска по произведению шкал.
RISK_NAMES: dict[int, str] = {1: "low", 2: "low", 3: "medium", 4: "medium", 6: "high", 9: "high"}

#: Роли — источники вопросов реестра: (роль, владелец ответа).
#:
#: Порядок важен: он определяет нумерацию `Q-1`, `Q-2`, … Сначала Product
#: Manager (его вопросы блокируют бизнес-анализ), потом Business Analyst
#: (блокируют системный анализ), потом System Analyst (блокируют архитектуру).
#:
#: Список живёт в реестре рецептов (`idea_to_spec.recipes`), а не здесь:
#: контракт артефактов и проверка покрытия должны знать, какие роли читает
#: рецепт `questions`, иначе у них две правды (D029).
QUESTION_SOURCES: tuple[tuple[str, str], ...] = RECIPE_ROLE_SOURCES["questions"]

#: Статус нового вопроса в реестре: ответа ещё нет.
OPEN_QUESTION_STATUS = "открыт"

#: Слова, которые не дают темы вопроса: они ничего не называют.
#:
#: Тема в реестре — короткий ключ («контур», «метрики», «данные»), а роль
#: отвечает строкой. Тема выводится из текста вопроса: берётся первое
#: содержательное слово. Это извлечение из ответа роли, а не выдумка —
#: слово действительно есть в вопросе.
QUESTION_TOPIC_STOPWORDS: frozenset[str] = frozenset(
    {
        "какой",
        "какая",
        "какие",
        "каких",
        "как",
        "что",
        "кто",
        "где",
        "почему",
        "зачем",
        "сколько",
        "нужно",
        "достаточно",
        "какие-либо",
        "есть",
        "нет",
        "при",
        "на",
        "в",
        "для",
        "от",
        "без",
        "через",
        "после",
        "перед",
        "между",
        "под",
        "над",
        "или",
        "и",
        "а",
        "то",
        "если",
        "чтобы",
        "каким",
        "каким образом",
    }
)


def load_contract(root: Path = REPO_ROOT) -> Mapping[str, Any]:
    """Прочитать контракт артефактов.

    Args:
        root: Корень репозитория.

    Returns:
        Разобранный контракт.
    """

    data = yaml.safe_load((root / CONTRACT_PATH).read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _resolve(container: object, path: str) -> tuple[bool, object]:
    """Разрешить путь в объекте ответа роли.

    Args:
        container: Объект, в котором ищется путь.
        path: Путь через точку (`acceptance_criteria.0.given`).

    Returns:
        Пара «найдено ли значение, значение».
    """

    node: object = container
    for step in path.split("."):
        if isinstance(node, dict) and step in node:
            node = node[step]
            continue
        if isinstance(node, list) and step.isdigit():
            index = int(step)
            if index >= len(node):
                return False, None
            node = node[index]
            continue
        return False, None
    return True, node


def _cell_text(value: object) -> str:
    """Привести значение к тексту ячейки.

    Args:
        value: Значение из ответа роли.

    Returns:
        Текст ячейки; пустая строка, если значения нет.
    """

    if value is None:
        return ""
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value.strip()
    return str(value)


def _format_list(value: object) -> str:
    """Склеить список в ячейку.

    Args:
        value: Список из ответа роли.

    Returns:
        Элементы через `; `.
    """

    if not isinstance(value, list):
        return _cell_text(value)
    return "; ".join(_cell_text(item) for item in value if _cell_text(item))


def _format_bdd(value: object) -> str:
    """Собрать критерий приёмки из объекта с `id` и Given/When/Then.

    Маркеры `Given`, `When`, `Then` обязательны: `check_run` требует их в
    ячейке для требования с высоким риском, и без них критерий нечем принять.

    Args:
        value: Объект критерия из ответа роли.

    Returns:
        Строка вида `AC-1. Given ..., When ..., Then ...`.
    """

    if not isinstance(value, dict):
        return _cell_text(value)
    parts: list[str] = []
    for label, key in (("Given", "given"), ("When", "when"), ("Then", "then")):
        text = _cell_text(value.get(key))
        if text:
            parts.append(f"{label} {text}")
    body = ", ".join(parts)
    identifier = _cell_text(value.get("id"))
    if not body:
        return identifier
    return f"{identifier}. {body}" if identifier else body


def _format_id_name(value: object) -> str:
    """Собрать персону как `P-1 «Имя»`.

    Args:
        value: Объект персоны из ответа роли.

    Returns:
        Идентификатор и имя в одной ячейке.
    """

    if not isinstance(value, dict):
        return _cell_text(value)
    identifier = _cell_text(value.get("id"))
    name = _cell_text(value.get("name"))
    if identifier and name:
        return f"{identifier} «{name}»"
    return identifier or name


def _format_risk_score(value: object) -> str:
    """Посчитать риск как Likelihood × Impact.

    Args:
        value: Объект риска из ответа роли.

    Returns:
        Название риска (`low`/`medium`/`high`).
    """

    if not isinstance(value, dict):
        return ""
    likelihood = RISK_SCALE.get(_cell_text(value.get("likelihood")).lower(), 0)
    impact = RISK_SCALE.get(_cell_text(value.get("impact")).lower(), 0)
    if not likelihood or not impact:
        return ""
    return RISK_NAMES.get(likelihood * impact, "")


def _format_goal_with_jobs(entry: Mapping[str, Any]) -> str:
    """Собрать цель сценария вместе со ссылками на работы.

    Связь use case → работа обязательна для гейта: без неё `check_run`
    считает сценарий нетрассированным. Ссылка пишется в скобках, как в
    эталонных прогонах: `создать заметку (J-1)`.

    Args:
        entry: Сценарий из ответа System Analyst.

    Returns:
        Текст ячейки.
    """

    goal = _cell_text(entry.get("goal"))
    jobs = entry.get("jobs")
    references = (
        ", ".join(_cell_text(item) for item in jobs if _cell_text(item))
        if isinstance(jobs, list)
        else ""
    )
    if not references:
        return goal
    return f"{goal} ({references})" if goal else f"({references})"


def _format_value(value: object, fmt: str) -> str:
    """Отформатировать значение ответа роли по формату контракта.

    Args:
        value: Значение из ответа роли.
        fmt: Формат (`text`, `list`, `bdd`, `id_name`).

    Returns:
        Текст ячейки.
    """

    if fmt == "list":
        return _format_list(value)
    if fmt == "bdd":
        return _format_bdd(value)
    if fmt == "id_name":
        return _format_id_name(value)
    return _cell_text(value)


def _column_spec(column: Any) -> tuple[str | None, str, str | None]:
    """Разобрать описание колонки контракта.

    Args:
        column: Значение из `columns` контракта.

    Returns:
        Кортеж `(путь, формат, рецепт)`.
    """

    if isinstance(column, str):
        return column, "text", None
    if isinstance(column, dict):
        path = column.get("path")
        recipe = column.get("recipe")
        fmt = column.get("format", "text")
        return (
            str(path) if path is not None else None,
            str(fmt),
            str(recipe) if recipe is not None else None,
        )
    return None, "text", None


def _render_row(entry: Mapping[str, Any], columns: Mapping[str, Any]) -> list[str]:
    """Собрать строку таблицы из объекта ответа роли.

    Args:
        entry: Объект из массива ответа роли.
        columns: Описание колонок из контракта.

    Returns:
        Список ячеек в порядке колонок контракта.
    """

    cells: list[str] = []
    for description in columns.values():
        path, fmt, recipe = _column_spec(description)
        if recipe == "risk_score":
            cells.append(_format_risk_score(entry))
            continue
        if recipe == "persona_cell":
            cells.append(_format_id_name(entry))
            continue
        if recipe == "goal_with_jobs":
            cells.append(_format_goal_with_jobs(entry))
            continue
        if path is None:
            cells.append("")
            continue
        found, value = _resolve(entry, path)
        cells.append(_format_value(value, fmt) if found else "")
    return cells


def _render_table(columns: Mapping[str, Any], rows: list[list[str]]) -> str:
    """Собрать markdown-таблицу.

    Args:
        columns: Описание колонок из контракта (порядок задаёт порядок колонок).
        rows: Строки таблицы.

    Returns:
        Текст таблицы с шапкой и разделителем.
    """

    header = list(columns)
    lines = ["| " + " | ".join(header) + " |"]
    lines.append("|" + "|".join(["---"] * len(header)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _sort_key(entry: Mapping[str, Any]) -> tuple[int, str]:
    """Ключ сортировки строки: по числовой части идентификатора.

    Args:
        entry: Объект из массива ответа роли.

    Returns:
        Ключ сортировки (у идентификаторов без числа — в конце).
    """

    identifier = _cell_text(entry.get("id"))
    digits = "".join(char for char in identifier if char.isdigit())
    return (int(digits) if digits else 10**6, identifier)


def _find_heading(lines: list[str], anchor: str) -> int:
    """Найти заголовок раздела по имени.

    Заголовок ищется по последнему уровню `#`: в шаблоне
    `business-requirements.md` есть и `# Бизнес-требования` (документ), и
    `## Бизнес-требования` (раздел с таблицей). Совпадение с документом
    увело бы замену не в тот раздел.

    Args:
        lines: Строки файла.
        anchor: Имя раздела.

    Returns:
        Индекс строки заголовка или -1, если раздела нет.
    """

    matches = [
        index
        for index, line in enumerate(lines)
        if line.lstrip("#").strip() == anchor and line.lstrip().startswith("##")
    ]
    if matches:
        return matches[0]
    fallback = [index for index, line in enumerate(lines) if line.lstrip("#").strip() == anchor]
    return fallback[0] if fallback else -1


def _replace_table(text: str, anchor: str, table: str) -> str:
    """Заменить таблицу в разделе шаблона.

    Args:
        text: Текст шаблона.
        anchor: Заголовок раздела с таблицей.
        table: Новая таблица.

    Returns:
        Текст с заменённой таблицей.
    """

    lines = text.splitlines()
    heading = _find_heading(lines, anchor)
    if heading < 0:
        return text

    first = -1
    last = -1
    for index in range(heading + 1, len(lines)):
        if lines[index].strip().startswith("|"):
            if first < 0:
                first = index
            last = index
            continue
        if first >= 0:
            break
    if first < 0:
        return text
    return "\n".join(lines[:first] + table.splitlines() + lines[last + 1 :])


def _matrix_rows(
    requirements: list[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> list[list[str]]:
    """Собрать строки матрицы трассировки из требований и плана.

    Матрица — производная: её не пишет ни одна роль. Строится из FR (с их
    источником BR, критерием приёмки и статусом) и плана (задача `T-*`,
    закрывающая требование).

    Args:
        requirements: Функциональные требования из ответа System Analyst.
        plan: План из ответа Project Manager.

    Returns:
        Список строк матрицы.
    """

    tasks = plan.get("tasks")
    task_list = (
        [item for item in tasks if isinstance(item, Mapping)] if isinstance(tasks, list) else []
    )

    rows: list[list[str]] = []
    for requirement in requirements:
        identifier = _cell_text(requirement.get("id"))
        if not identifier:
            continue
        source = _cell_text(requirement.get("source"))
        criteria = requirement.get("acceptance_criteria")
        criterion_id = ""
        if isinstance(criteria, list) and criteria:
            first = criteria[0]
            if isinstance(first, Mapping):
                criterion_id = _cell_text(first.get("id"))
        status = _cell_text(requirement.get("status")) or "draft"

        # Задача, закрывающая требование: первая по requirement_refs.
        task_id = ""
        for task in task_list:
            refs = task.get("requirement_refs")
            if isinstance(refs, list) and identifier in [str(ref) for ref in refs]:
                task_id = _cell_text(task.get("id"))
                break

        rows.append(
            [
                f"G-1 {source}" if source else "G-1",
                f"{source}, {identifier}" if source else identifier,
                "§3",
                criterion_id,
                "",
                task_id,
                "",
                status,
            ]
        )
    return rows


def _apply_scope(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить раздел «Приоритезация скоупа (MoSCoW)» из ответа роли.

    В шаблоне этот раздел — буллеты с плейсхолдерами `BR-1…BR-4`. Если их не
    заменить, `check_run` увидит в артефакте четыре неопределённых `BR-*` и
    скажет, что они не покрыты требованием.

    Args:
        text: Текст шаблона.
        answer: Ответ Business Analyst.

    Returns:
        Текст с заполненным разделом.
    """

    scope = answer.get("scope")
    if not isinstance(scope, Mapping):
        return text
    prioritization = scope.get("prioritization")
    if not isinstance(prioritization, Mapping):
        return text

    for label, key in SCOPE_SECTIONS:
        entries = prioritization.get(key)
        if not isinstance(entries, list):
            continue
        names = [_cell_text(item) for item in entries if _cell_text(item)]
        # Пустая категория заменяется тоже: иначе в артефакте останутся
        # плейсхолдеры `BR-2`, `BR-3`, `BR-4` из шаблона, и `check_run` увидит
        # в них неопределённые требования.
        replacement = f"- **{label}** — " + (", ".join(names) if names else "—")
        text = re.sub(rf"- \*\*{re.escape(label)}\*\*[^\n]*", replacement, text)
    return text


def _apply_acceptance_criteria(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить раздел «Критерии приёмки» из ответа роли.

    Args:
        text: Текст шаблона.
        answer: Ответ Business Analyst.

    Returns:
        Текст с заполненным разделом.
    """

    criteria = answer.get("acceptance_criteria")
    if not isinstance(criteria, list) or not criteria:
        return text

    lines = ["## Критерии приёмки", "", "| ID | Критерий | Как проверить |", "|---|---|---|"]
    for entry in criteria:
        if not isinstance(entry, Mapping):
            continue
        identifier = _cell_text(entry.get("id"))
        criterion = _cell_text(entry.get("text"))
        if not identifier:
            continue
        lines.append(f"| {identifier} | {criterion} |  |")

    lines.append("")
    pattern = re.compile(r"## Критерии приёмки.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _apply_data_section(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить раздел «6. Данные и безопасность» из ответа System Analyst.

    Раздел обязателен, если требование затрагивает персональные данные:
    `check_run` фиксирует «spec.md §6 не заполнен». Неизвестное записывается
    явно («не определено — допущение»), а не выдумывается.

    Args:
        text: Текст шаблона.
        answer: Ответ System Analyst.

    Returns:
        Текст с заполненным разделом.
    """

    data = answer.get("data")
    if not isinstance(data, list) or not data:
        return text

    fallback = "не определено — допущение"
    residency = _cell_text(answer.get("data_residency")) or fallback
    retention = _cell_text(answer.get("data_retention")) or fallback
    encryption = _cell_text(answer.get("data_encryption")) or fallback

    lines = [
        "## 6. Данные и безопасность",
        "",
        "- **Классификация данных:** " + "; ".join(_cell_text(item) for item in data),
        f"- **Data residency (локализация):** {residency}",
        f"- **Срок хранения и удаление:** {retention}",
        f"- **Шифрование:** {encryption}",
        "",
        "### Сущности",
        "",
        "не определено — допущение",
        "",
    ]

    pattern = re.compile(r"## 6\. Данные и безопасность.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _apply_integrations(text: str, answers: Mapping[str, Any]) -> str:
    """Заполнить раздел «5. Интеграции» из интеграций двух ролей (TRUST-0.3, D2).

    §5 раньше был пустой таблицей: `system-analyst.integrations` есть в ответе
    роли, но не вёл в артефакт (F051), а `architect.integrations` не
    использовался вовсе (F052). От §5 зависит пункт SA-04 гейта.

    Строки берутся из двух источников и не дублируются:
    - Architect: направление (`from` → `to`), контракт и безопасность —
      самая полная запись;
    - System Analyst: имя внешней системы (строка) — заносится, если оно
      не совпало с целью интеграции Architect.

    Args:
        text: Текст шаблона.
        answers: Ответы ролей (нужны обе роли).

    Returns:
        Текст с заполненным разделом (или исходный, если интеграций нет).
    """

    rows: list[list[str]] = []
    seen: set[str] = set()

    architect = _role_answer(answers, "architect").get("integrations")
    if isinstance(architect, list):
        for entry in architect:
            if not isinstance(entry, Mapping):
                continue
            from_system = _cell_text(entry.get("from"))
            to_system = _cell_text(entry.get("to"))
            contract = _cell_text(entry.get("contract"))
            security = _cell_text(entry.get("security"))
            if not (from_system or to_system or contract):
                continue
            cell = contract + (f" (безопасность: {security})" if security else "")
            rows.append([from_system or "—", to_system or "—", cell or "—"])
            if to_system:
                seen.add(to_system)

    analyst = _role_answer(answers, "system-analyst").get("integrations")
    if isinstance(analyst, list):
        for item in analyst:
            name = _cell_text(item)
            if not name or name in seen:
                continue
            rows.append(["—", name, "—"])

    if not rows:
        return text

    lines = ["## 5. Интеграции", "", "| Откуда | Куда | Контракт |", "|---|---|---|"]
    lines.extend(f"| {origin} | {target} | {contract} |" for origin, target, contract in rows)
    lines.append("")
    pattern = re.compile(r"## 5\. Интеграции.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _apply_components(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить раздел «9. Архитектура и процессы» из ответа Architect.

    §9 — источник для C4 и DFD. Без него диаграммы не выводятся, а
    `architect.components` не использовался вовсе (F052). Раздел собирается
    из компонентов; процессы DFD — производная от интеграций (направление
    `from → to`), узлы из имён. RTO/RPO остаются «не определено», пока
    `architect.risk_controls` — объявленный долг (TRUST-0.3 закрывает §5 и §9).

    Args:
        text: Текст шаблона.
        answer: Ответ Architect.

    Returns:
        Текст с заполненным разделом (или исходный, если компонентов нет).
    """

    components = answer.get("components")
    if not isinstance(components, list) or not components:
        return text

    component_lines: list[str] = []
    names: list[str] = []
    responsibilities: dict[str, str] = {}
    for entry in components:
        if not isinstance(entry, Mapping):
            continue
        name = _cell_text(entry.get("name"))
        if not name:
            continue
        responsibility = _cell_text(entry.get("responsibility"))
        names.append(name)
        responsibilities[name] = responsibility
        constraints = entry.get("regional_constraints")
        constraints_text = (
            ", ".join(_cell_text(item) for item in constraints if _cell_text(item))
            if isinstance(constraints, list)
            else ""
        )
        line = f"- {name}" + (f" — {responsibility}" if responsibility else "")
        if constraints_text:
            line += f" (ограничения: {constraints_text})"
        component_lines.append(line)

    if not component_lines:
        return text

    process_lines: list[str] = []
    integrations = answer.get("integrations")
    if isinstance(integrations, list):
        for entry in integrations:
            if not isinstance(entry, Mapping):
                continue
            from_system = _cell_text(entry.get("from"))
            to_system = _cell_text(entry.get("to"))
            if not (from_system or to_system):
                continue
            contract = _cell_text(entry.get("contract"))
            process_lines.append(
                f"{len(process_lines) + 1}. {from_system or '—'} → {to_system or '—'}"
                + (f": {contract}" if contract else "")
            )
    if not process_lines:
        process_lines = [
            f"{index}. {name}"
            + (f" — {responsibilities[name]}" if responsibilities.get(name) else "")
            for index, name in enumerate(names, 1)
        ]

    lines = [
        "## 9. Архитектура и процессы",
        "",
        "**Слои / компоненты (C4):**",
        "",
        *component_lines,
        "",
        "**Процессы (DFD уровень 1):**",
        "",
        *process_lines,
        "",
        "**Хранилища (DFD / ER):**",
        "",
        "- не определено — допущение",
        "",
        "**Disaster Recovery (RTO / RPO):**",
        "",
        "| Компонент | RTO | RPO | Мера |",
        "|---|---|---|---|",
        "| не определено — допущение | — | — | — |",
        "",
    ]

    pattern = re.compile(r"## 9\. Архитектура и процессы.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _apply_cjm(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить `cjm.md` из ответа роли Designer (TRUST-0.4, D3).

    Роль Designer до этого в контракте не встречалась: все семь её полей
    были мертвы (F049), `cjm.md` оставался шаблоном, хотя от него зависит
    пункт SA-08 (доступность touchpoint). Таблица этапов берётся из
    `cjm.stages` (готовая структура: этап, touchpoint, действие, эмоция,
    боль, возможность); при их отсутствии — из `user_flows` (шаги × экраны
    × точки трения). Нарратив — из `cjm.narrative`, плюс пометки
    `accessibility` и `localization`.

    Args:
        text: Текст шаблона.
        answer: Ответ Designer.

    Returns:
        Текст с заполненными разделами.
    """

    designer = answer
    cjm = designer.get("cjm") if isinstance(designer.get("cjm"), Mapping) else {}

    rows: list[list[str]] = []
    stages = cjm.get("stages") if isinstance(cjm, Mapping) else None
    if isinstance(stages, list):
        for entry in stages:
            if not isinstance(entry, Mapping):
                continue
            stage = _cell_text(entry.get("stage"))
            if not stage:
                continue
            rows.append(
                [
                    stage,
                    _cell_text(entry.get("touchpoint")),
                    _cell_text(entry.get("action")),
                    _cell_text(entry.get("emotion")),
                    _cell_text(entry.get("pain")),
                    _cell_text(entry.get("opportunity")),
                ]
            )

    if not rows:
        screens = designer.get("screens")
        screen_names = (
            [
                _cell_text(item.get("name"))
                for item in screens
                if isinstance(item, Mapping) and _cell_text(item.get("name"))
            ]
            if isinstance(screens, list)
            else []
        )
        friction = designer.get("friction_points")
        first_pain = _cell_text(friction[0]) if isinstance(friction, list) and friction else ""
        flows = designer.get("user_flows")
        if isinstance(flows, list):
            index = 0
            for flow in flows:
                if not isinstance(flow, Mapping):
                    continue
                steps = flow.get("steps")
                if not isinstance(steps, list):
                    continue
                for step in steps:
                    action = _cell_text(step)
                    if not action:
                        continue
                    index += 1
                    touchpoint = (
                        screen_names[min(index - 1, len(screen_names) - 1)] if screen_names else ""
                    )
                    rows.append([f"{index}. {action}", touchpoint, action, "", first_pain, ""])

    if not rows:
        return text

    table_lines = [
        "| Этап | Touchpoint | Действие | Эмоция | Боль | Возможность |",
        "|---|---|---|---|---|---|",
    ]
    table_lines.extend("| " + " | ".join(cell or "—" for cell in row) + " |" for row in rows)
    text = _replace_table(text, "Таблица этапов", "\n".join(table_lines))

    narrative = _cell_text(cjm.get("narrative")) if isinstance(cjm, Mapping) else ""
    persona = _cell_text(cjm.get("persona")) if isinstance(cjm, Mapping) else ""
    notes: list[str] = []
    if persona:
        notes.append(f"Персона: **{persona}**.")
    if narrative:
        notes.append(narrative)
    accessibility = designer.get("accessibility")
    if isinstance(accessibility, Mapping):
        parts: list[str] = []
        if _cell_text(accessibility.get("wcag_level")):
            parts.append(f"WCAG {_cell_text(accessibility.get('wcag_level'))}")
        if _cell_text(accessibility.get("contrast_ratio")):
            parts.append(f"контраст {_cell_text(accessibility.get('contrast_ratio'))}")
        parts.append("клавиатура: " + ("да" if accessibility.get("keyboard_navigation") else "нет"))
        parts.append(
            "screen reader: "
            + ("протестирован" if accessibility.get("screen_reader_tested") else "не тестирован")
        )
        standards = accessibility.get("regional_standards")
        if isinstance(standards, list) and standards:
            parts.append("стандарты: " + ", ".join(_cell_text(item) for item in standards))
        notes.append("**Доступность:** " + "; ".join(part for part in parts if part) + ".")
    localization = designer.get("localization")
    if isinstance(localization, Mapping):
        locales = localization.get("supported_locales")
        locales_text = (
            ", ".join(_cell_text(item) for item in locales) if isinstance(locales, list) else ""
        )
        rtl = "да" if localization.get("rtl") else "нет"
        notes.append(f"**Локализация:** {locales_text or '—'}; RTL: {rtl}.")
    if notes:
        text = _replace_section_body(text, "Нарратив (от лица персоны)", "\n\n".join(notes))

    return text


def _write_spec(
    run_dir: Path,
    answers: Mapping[str, Any],
    root: Path,
    *,
    overwrite: bool = False,
) -> list[str]:
    """Собрать спецификацию из ответов System Analyst и Architect.

    Args:
        run_dir: Каталог прогона.
        answers: Ответы ролей.
        root: Корень репозитория.

    Returns:
        Список написанных файлов.
    """

    template_path = root / TEMPLATES_DIR / "spec-template.md"
    if not template_path.is_file():
        return []
    template_text = template_path.read_text(encoding="utf-8")

    artifact: Mapping[str, Any] = {}
    contract = load_contract(root)
    artifacts = contract.get("artifacts")
    if isinstance(artifacts, list):
        for entry in artifacts:
            if isinstance(entry, dict) and entry.get("recipe") == "spec":
                artifact = entry
                break

    text = _apply_sections(template_text, artifact, answers)
    if _write_artifact(run_dir / "spec.md", text, template_text, overwrite=overwrite):
        return ["spec.md"]
    return []


def _apply_adr(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить раздел «10. ADR» спецификации из ответа Architect.

    ADR обязателен: без него в `spec.md §10` остаётся шаблонная строка, и
    `check_run` фиксирует «не указаны последствия решения» — то есть прогон
    падает на формате, а не на содержании.

    Args:
        text: Текст шаблона.
        answer: Ответ Architect.

    Returns:
        Текст с заполненным разделом.
    """

    decisions = answer.get("adr")
    if not isinstance(decisions, list) or not decisions:
        return text

    lines = [
        "## 10. ADR",
        "",
        "| ID | Решение | Контекст | Статус | Рассмотренные альтернативы (Pros/Cons) | Последствия |",
        "|---|---|---|---|---|---|",
    ]
    for entry in decisions:
        if not isinstance(entry, Mapping):
            continue
        identifier = _cell_text(entry.get("id"))
        if not identifier:
            continue
        alternatives = entry.get("alternatives_considered")
        rendered = (
            "<br>".join(
                f"{index}. {_cell_text(item)}" for index, item in enumerate(alternatives, 1)
            )
            if isinstance(alternatives, list)
            else ""
        )
        lines.append(
            f"| {identifier} | {_cell_text(entry.get('decision'))} "
            f"| {_cell_text(entry.get('context'))} | {_cell_text(entry.get('status'))} "
            f"| {rendered} | {_cell_text(entry.get('consequences'))} |"
        )
    lines.append("")

    pattern = re.compile(r"## 10\. ADR.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _replace_section_body(text: str, heading: str, body: str) -> str:
    """Заменить тело раздела `## <heading>` на `body`, сохранив заголовок.

    Пустое тело не оставляет шаблонный плейсхолдер: раздел получает пометку
    «нет данных». Правило TRUST-0.2: пустое поле ответа роли — не повод
    выдумывать значение.

    Args:
        text: Текст шаблона.
        heading: Заголовок раздела без `## `.
        body: Новое тело раздела.

    Returns:
        Текст с заменённым телом раздела (или исходный, если раздела нет).
    """

    rendered = body.strip() or "**нет данных** — роль не дала значения (допущение)."
    pattern = re.compile(rf"## {re.escape(heading)}\n.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub(f"## {heading}\n\n{rendered}\n", text, count=1)


def _apply_flat_section(text: str, heading: str, value: object) -> str:
    """Заполнить плоский раздел строкой из ответа роли (AS-IS, TO-BE, Вопрос)."""

    return _replace_section_body(text, heading, _cell_text(value))


def _apply_brief_question(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §Вопрос brief.md из `problem_statement` Product Manager."""

    return _apply_flat_section(text, "Вопрос", answer.get("problem_statement"))


def _apply_brief_goal(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §Цель brief.md из `success_metric` и `out_of_scope` PM."""

    parts: list[str] = []
    metric = answer.get("success_metric")
    if isinstance(metric, Mapping):
        name = _cell_text(metric.get("name"))
        target = _cell_text(metric.get("target"))
        baseline = _cell_text(metric.get("baseline"))
        line = f"**Метрика успеха:** {name}" if name else "**Метрика успеха:** нет данных"
        if target:
            line += f"; цель: {target}"
        if baseline:
            line += f"; база: {baseline}"
        parts.append(line)
    out_of_scope = answer.get("out_of_scope")
    if isinstance(out_of_scope, list):
        names = [_cell_text(item) for item in out_of_scope if _cell_text(item)]
        if names:
            parts.append("**Вне scope (граница):** " + ", ".join(names))
    return _replace_section_body(text, "Цель", "\n\n".join(parts))


def _apply_brief_constraints(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §Ограничения brief.md из `constraints` Product Manager."""

    constraints = answer.get("constraints")
    if not isinstance(constraints, list):
        return _replace_section_body(text, "Ограничения", "")
    body = "\n".join(f"- {_cell_text(item)}" for item in constraints if _cell_text(item))
    return _replace_section_body(text, "Ограничения", body)


def _apply_brief_contour(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §Контур brief.md из `contour` Business Analyst."""

    return _apply_flat_section(text, "Контур", answer.get("contour"))


def _apply_business_personas(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §Персоны business-requirements.md из `personas` BA (BA-03).

    Базовая таблица персон живёт в `personas.md`, но BA-gate ищет персон и в
    `business-requirements.md` — без этого раздела пункт BA-03 падал на
    шаблоне.
    """

    personas = answer.get("personas")
    if not isinstance(personas, list) or not personas:
        return text
    lines = ["## Персоны", "", "| Персона | Роль | Контекст |", "|---|---|---|"]
    for entry in personas:
        if not isinstance(entry, Mapping):
            continue
        persona = _format_id_name(entry)
        if not persona:
            continue
        role = _cell_text(entry.get("role"))
        context = _cell_text(entry.get("context"))
        lines.append(f"| {persona} | {role} | {context} |")
    lines.append("")
    pattern = re.compile(r"## Персоны.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _apply_business_contour(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §Контур business-requirements.md из `contour` BA (BA-03)."""

    return _apply_flat_section(text, "Контур", answer.get("contour"))


def _apply_validation_fact_check(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §«Итог» и §«Находки» validation-report.md из ответа fact-check."""

    outputs = answer.get("outputs")
    findings = outputs.get("findings") if isinstance(outputs, Mapping) else None
    if not isinstance(findings, list):
        return text
    entries = [
        entry
        for entry in findings
        if isinstance(entry, Mapping) and _cell_text(entry.get("claim"))
    ]
    if not entries:
        return text

    counts = {"подтверждено": 0, "требует проверки": 0, "нет данных": 0}
    lines = [
        "## Находки",
        "",
        "| # | Утверждение | Статус | Причина | Где в спеке |",
        "|---|---|---|---|---|",
    ]
    for index, entry in enumerate(entries, 1):
        status = _cell_text(entry.get("status"))
        reason = _cell_text(entry.get("reason")) or _cell_text(entry.get("source"))
        lines.append(
            f"| {index} | {_cell_text(entry.get('claim'))} | {status} "
            f"| {reason} | {_cell_text(entry.get('artifact'))} |"
        )
        key = status.lower()
        if key in counts:
            counts[key] += 1
    lines.append("")

    pattern = re.compile(r"## Находки.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    text = pattern.sub("\n".join(lines), text, count=1)

    summary = {
        "Всего утверждений": len(entries),
        "Подтверждено": counts["подтверждено"],
        "Требует проверки": counts["требует проверки"],
        "Нет данных": counts["нет данных"],
    }
    for label, value in summary.items():
        text = re.sub(rf"- {re.escape(label)}:[^\n]*", f"- {label}: {value}", text)
    return text


def _apply_validation_critic(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §«Противоречия» и §«Что исправить в спеке» из ответа critic."""

    findings = answer.get("findings")
    if not isinstance(findings, list):
        return text
    entries = [entry for entry in findings if isinstance(entry, Mapping)]

    contradictions = [
        entry
        for entry in entries
        if str(entry.get("status") or "").strip().lower() == "противоречие"
    ]
    if contradictions:
        lines = [
            "## Противоречия",
            "",
            "| Что с чем | Ось (направление / величина) | Решение |",
            "|---|---|---|",
        ]
        for entry in contradictions:
            lines.append(
                f"| {_cell_text(entry.get('where'))} | {_cell_text(entry.get('why'))} "
                f"| {_cell_text(entry.get('fix'))} |"
            )
        lines.append("")
        body = "\n".join(lines)
    else:
        body = "## Противоречия\n\nПротиворечий не найдено.\n"

    pattern = re.compile(r"## Противоречия.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is not None:
        text = pattern.sub(body, text, count=1)

    fixes = [
        f"- [ ] {_cell_text(entry.get('where'))}: {_cell_text(entry.get('fix'))}"
        for entry in entries
        if _cell_text(entry.get("fix"))
    ]
    if fixes:
        fixes_body = "## Что исправить в спеке\n\n" + "\n".join(fixes) + "\n"
        fix_pattern = re.compile(r"## Что исправить в спеке.*?(?=\n## |\Z)", re.S)
        if fix_pattern.search(text) is not None:
            text = fix_pattern.sub(fixes_body, text, count=1)
    return text


def _apply_privacy_impact(text: str, answer: Mapping[str, Any]) -> str:
    """Заполнить §«Privacy & Compliance Impact» из `scope.privacy_impact` BA."""

    scope = answer.get("scope")
    impact = scope.get("privacy_impact") if isinstance(scope, Mapping) else None
    if not isinstance(impact, Mapping) or not impact:
        return text
    personal = _cell_text(impact.get("personal_data")) or "не определено"
    triggers = impact.get("regulatory_triggers")
    trigger_list = (
        [_cell_text(item) for item in triggers if _cell_text(item)]
        if isinstance(triggers, list)
        else []
    )
    dpia = _cell_text(impact.get("dpia_required")) or "не определено"
    dpia_reason = _cell_text(impact.get("dpia_reason"))
    dpia_line = f"- **Требуется ли DPIA / оценка воздействия:** {dpia}"
    if dpia_reason:
        dpia_line += f" — {dpia_reason}"
    lines = [
        "## Privacy & Compliance Impact",
        "",
        f"- **Обрабатываются ли ПДн:** {personal}",
        "- **Триггеры регуляторики:** " + (", ".join(trigger_list) or "не применимо"),
        dpia_line,
        "- **Data residency:** см. `spec.md §6`",
        "",
    ]
    pattern = re.compile(r"## Privacy & Compliance Impact.*?(?=\n## |\Z)", re.S)
    if pattern.search(text) is None:
        return text
    return pattern.sub("\n".join(lines), text, count=1)


def _apply_sections(
    text: str,
    artifact: Mapping[str, Any],
    answers: Mapping[str, Any],
) -> str:
    """Применить рецепты разделов к тексту шаблона.

    Рецепт раздела может требовать другую роль, чем та, что даёт таблицу:
    ADR в `spec.md §10` пишет Architect, а данные в `§6` — System Analyst.
    Роль рецепта объявлена в контракте (`sections[].role`).

    Args:
        text: Текст шаблона.
        artifact: Запись контракта.
        answers: Ответы ролей.

    Returns:
        Текст с заполненными разделами.
    """

    sections = artifact.get("sections")
    if not isinstance(sections, list):
        return text
    for section in sections:
        if not isinstance(section, Mapping):
            continue
        recipe = str(section.get("recipe") or "")
        role = str(section.get("role") or "")
        answer = _role_answer(answers, role) if role else {}
        if recipe == "scope":
            text = _apply_scope(text, answer)
        elif recipe == "acceptance_criteria":
            text = _apply_acceptance_criteria(text, answer)
        elif recipe == "adr":
            text = _apply_adr(text, answer)
        elif recipe == "data_section":
            text = _apply_data_section(text, answer)
        elif recipe == "integrations":
            text = _apply_integrations(text, answers)
        elif recipe == "components":
            text = _apply_components(text, answer)
        elif recipe == "cjm":
            text = _apply_cjm(text, answer)
        elif recipe == "brief_question":
            text = _apply_brief_question(text, answer)
        elif recipe == "brief_goal":
            text = _apply_brief_goal(text, answer)
        elif recipe == "brief_constraints":
            text = _apply_brief_constraints(text, answer)
        elif recipe == "brief_contour":
            text = _apply_brief_contour(text, answer)
        elif recipe == "as_is":
            text = _apply_flat_section(text, "AS-IS", answer.get("as_is"))
        elif recipe == "to_be":
            text = _apply_flat_section(text, "TO-BE", answer.get("to_be"))
        elif recipe == "business_personas":
            text = _apply_business_personas(text, answer)
        elif recipe == "business_contour":
            text = _apply_business_contour(text, answer)
        elif recipe == "validation_fact_check":
            text = _apply_validation_fact_check(text, answer)
        elif recipe == "validation_critic":
            text = _apply_validation_critic(text, answer)
        elif recipe == "privacy_impact":
            text = _apply_privacy_impact(text, answer)
    return text


def _question_topic(text: str) -> str:
    """Вывести тему вопроса из его текста.

    Тема в реестре — короткий ключ («контур», «метрики», «данные»), а роль
    отвечает строкой. Ключ берётся из самого вопроса: первое содержательное
    слово. Ничего не выдумывается — слово есть в тексте.

    Args:
        text: Текст вопроса.

    Returns:
        Тема вопроса (пустая строка, если в тексте нет содержательного слова).
    """

    cleaned = re.sub(r"[?!.,:;()\[\]\"«»]", " ", text.lower())
    for word in cleaned.split():
        if word in QUESTION_TOPIC_STOPWORDS or len(word) < 3:
            continue
        return word
    return ""


def _question_rows(answers: Mapping[str, Any]) -> list[dict[str, str]]:
    """Собрать строки реестра вопросов из ответов ролей.

    Роли отвечают в `open_questions` **строкой** («какой контур: B2C или
    B2B?») — это объявленный формат ответа (`prompts/schemas.yaml`), и
    менять его значит менять контракт роли и eval-кейсы. Поэтому строка
    разбирается на части по трём разделителям, которые шаблон реестра уже
    описывает как «Вопрос: … Зачем я это спрашиваю: … Термины: …»:
    `prompts/orchestrator.md`, раздел «Формат вопроса».

    Порядок ролей: Product Manager → Business Analyst → System Analyst.
    Роль задаёт владельца ответа: кто отвечает на этот вопрос.

    Один и тот же вопрос из двух ролей — одна строка: реестр без
    дедупликации показал бы его дважды, и `check_run` счёл бы это повтором
    темы закрытого вопроса.

    Args:
        answers: Ответы ролей по именам.

    Returns:
        Список строк реестра (каждая — поля строки таблицы).
    """

    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for role, owner in QUESTION_SOURCES:
        answer = _role_answer(answers, role)
        questions = answer.get("open_questions")
        if not isinstance(questions, list):
            continue
        for item in questions:
            text = _cell_text(item)
            if not text:
                continue
            key = text.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "id": "",
                    "topic": _question_topic(text),
                    "text": text,
                    "why": "",
                    "owner": owner,
                    "status": OPEN_QUESTION_STATUS,
                    "stage": "",
                    "source": "",
                    "artifacts": "",
                    "reopens": "",
                }
            )
    for index, row in enumerate(rows, start=1):
        row["id"] = f"Q-{index}"
    return rows


def _write_questions(
    run_dir: Path,
    answers: Mapping[str, Any],
    root: Path,
    *,
    overwrite: bool = False,
) -> list[str]:
    """Собрать реестр вопросов — производный артефакт.

    Реестр между этапами: его ведёт не одна роль, а сборщик — он видит
    вопросы всех ролей и может их объединить. До реестра рецептов
    объявленный `recipe: questions` молча пропускался, и вопросы из ответов
    ролей не попадали в файл вовсе (F045).

    Args:
        run_dir: Каталог прогона.
        answers: Ответы ролей.
        root: Корень репозитория (шаблон и контракт).

    Returns:
        Список написанных файлов.
    """

    rows = _question_rows(answers)
    if not rows:
        return []

    contract = load_contract(root)
    artifacts = contract.get("artifacts")
    columns: Mapping[str, Any] = {}
    template_name = "open-questions.md"
    anchor = "Открытые вопросы"
    if isinstance(artifacts, list):
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            if artifact.get("recipe") != "questions":
                continue
            raw_columns = artifact.get("columns")
            if isinstance(raw_columns, dict):
                columns = raw_columns
            template_name = str(artifact.get("template") or template_name)
            anchor = str(artifact.get("anchor") or anchor)
    if not columns:
        return []

    template_path = root / TEMPLATES_DIR / template_name
    if not template_path.is_file():
        return []
    template_text = template_path.read_text(encoding="utf-8")

    table = _render_table(columns, [_question_row_cells(row, columns) for row in rows])
    text = _replace_table(template_text, anchor, table)
    if _write_artifact(run_dir / "open-questions.md", text, template_text, overwrite=overwrite):
        return ["open-questions.md"]
    return []


def _question_row_cells(row: Mapping[str, str], columns: Mapping[str, Any]) -> list[str]:
    """Собрать ячейки строки реестра по описанию колонок.

    Args:
        row: Поля строки реестра.
        columns: Описание колонок из контракта.

    Returns:
        Список ячеек в порядке колонок контракта.
    """

    cells: list[str] = []
    for description in columns.values():
        path, _fmt, recipe = _column_spec(description)
        key = str(recipe or path or "")
        # Имя рецепта ячейки — `question_id`, а поле строки реестра — `id`:
        # ключ берётся по суффиксу после префикса `question_`.
        field = key.removeprefix("question_") if key.startswith("question_") else key
        cells.append(row.get(field, ""))
    return cells


def _write_matrix(
    run_dir: Path,
    answers: Mapping[str, Any],
    root: Path,
    *,
    overwrite: bool = False,
) -> list[str]:
    """Собрать матрицу трассировки — производный артефакт.

    Args:
        run_dir: Каталог прогона.
        answers: Ответы ролей.
        root: Корень репозитория.

    Returns:
        Список написанных файлов.
    """

    requirements = _role_answer(answers, "system-analyst").get("functional_requirements")
    plan = _role_answer(answers, "project-manager")
    if not isinstance(requirements, list) or not plan:
        return []

    rows = _matrix_rows(
        [item for item in requirements if isinstance(item, Mapping)],
        plan,
    )
    if not rows:
        return []

    contract = load_contract(root)
    artifacts = contract.get("artifacts")
    columns: Mapping[str, Any] = {}
    template_name = "traceability-matrix.md"
    anchor = "Traceability Matrix"
    if isinstance(artifacts, list):
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            if artifact.get("recipe") != "matrix":
                continue
            raw_columns = artifact.get("columns")
            if isinstance(raw_columns, dict):
                columns = raw_columns
            template_name = str(artifact.get("template") or template_name)
            anchor = str(artifact.get("anchor") or anchor)
    if not columns:
        return []

    template_path = root / TEMPLATES_DIR / template_name
    if not template_path.is_file():
        return []
    template_text = template_path.read_text(encoding="utf-8")
    table = _render_table(columns, rows)
    text = _replace_table(template_text, anchor, table)
    if _write_artifact(run_dir / "traceability-matrix.md", text, template_text, overwrite=overwrite):
        return ["traceability-matrix.md"]
    return []


#: Статус задачи → колонка Kanban-доски. Неизвестный статус → «To Do»:
#: задача, у которой статус ещё не уточнён, не должна «исчезнуть» с доски.
_KANBAN_COLUMNS: dict[str, str] = {
    "todo": "To Do",
    "in_progress": "In Progress",
    "review": "Review",
    "done": "Done",
}


def _kanban_cells(tasks: list[Mapping[str, Any]]) -> dict[str, str]:
    """Сгруппировать задачи по статусу в колонки Kanban-доски.

    Args:
        tasks: Задачи из ответа Project Manager.

    Returns:
        Отображение «колонка → идентификаторы `T-*` через запятую».
    """

    grouped: dict[str, list[str]] = {name: [] for name in _KANBAN_COLUMNS.values()}
    for task in tasks:
        identifier = _cell_text(task.get("id"))
        if not identifier:
            continue
        status = _cell_text(task.get("status")).strip().lower()
        column = _KANBAN_COLUMNS.get(status, "To Do")
        grouped[column].append(identifier)
    return {name: ", ".join(ids) for name, ids in grouped.items()}


def _write_kanban(
    run_dir: Path,
    answers: Mapping[str, Any],
    root: Path,
    *,
    overwrite: bool = False,
) -> list[str]:
    """Собрать Kanban-доску — производный артефакт из статусов задач.

    Доска — производная от плана: единственный источник статуса — `status`
    задачи (`plan.json`), ручная правка доски расходится с планом. Строка
    доски — одна; колонки — статусы, ячейки — идентификаторы `T-*`.

    Args:
        run_dir: Каталог прогона.
        answers: Ответы ролей.
        root: Корень репозитория (шаблон и контракт).

    Returns:
        Список написанных файлов.
    """

    plan = _role_answer(answers, "project-manager")
    raw_tasks = plan.get("tasks")
    if not isinstance(raw_tasks, list):
        return []
    tasks = [item for item in raw_tasks if isinstance(item, Mapping)]
    if not tasks:
        return []

    contract = load_contract(root)
    artifacts = contract.get("artifacts")
    columns: Mapping[str, Any] = {}
    template_name = "kanban-board.md"
    anchor = "Kanban"
    if isinstance(artifacts, list):
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            if artifact.get("recipe") != "kanban":
                continue
            raw_columns = artifact.get("columns")
            if isinstance(raw_columns, dict):
                columns = raw_columns
            template_name = str(artifact.get("template") or template_name)
            anchor = str(artifact.get("anchor") or anchor)
    if not columns:
        return []

    template_path = root / TEMPLATES_DIR / template_name
    if not template_path.is_file():
        return []
    template_text = template_path.read_text(encoding="utf-8")

    grouped = _kanban_cells(tasks)
    row = [grouped.get(name, "") for name in columns]
    table = _render_table(columns, [row])
    text = _replace_table(template_text, anchor, table)
    if _write_artifact(run_dir / "kanban-board.md", text, template_text, overwrite=overwrite):
        return ["kanban-board.md"]
    return []


def _replace_first_table(text: str, table: str) -> str:
    """Заменить первую таблицу файла (заголовок-раздел ей не нужен).

    Args:
        text: Текст шаблона.
        table: Новая таблица.

    Returns:
        Текст с заменённой таблицей.
    """

    lines = text.splitlines()
    first = -1
    last = -1
    for index, line in enumerate(lines):
        if line.strip().startswith("|"):
            if first < 0:
                first = index
            last = index
        elif first >= 0:
            break
    if first < 0:
        return text
    return "\n".join(lines[:first] + table.splitlines() + lines[last + 1 :])


def _write_hallucination_log(
    run_dir: Path,
    answers: Mapping[str, Any],
    root: Path,
    *,
    overwrite: bool = False,
) -> list[str]:
    """Собрать `hallucination-log.md` из находок fact-check.

    В журнал идут утверждения, которые fact-check понизил (требует проверки / нет
    данных) — «додуманное» и не подтверждённое источником.

    Args:
        run_dir: Каталог прогона.
        answers: Ответы ролей.
        root: Корень репозитория (шаблон).
        overwrite: Писать поверх заполненного артефакта (машинный прогон).

    Returns:
        Список написанных файлов.
    """

    answer = _role_answer(answers, "fact-check")
    outputs = answer.get("outputs")
    findings = outputs.get("findings") if isinstance(outputs, Mapping) else None
    if not isinstance(findings, list):
        return []
    lowered = [
        entry
        for entry in findings
        if isinstance(entry, Mapping)
        and _cell_text(entry.get("claim"))
        and str(entry.get("status") or "").strip().lower() != "подтверждено"
    ]
    if not lowered:
        return []

    template_path = root / TEMPLATES_DIR / "hallucination-log.md"
    if not template_path.is_file():
        return []
    template_text = template_path.read_text(encoding="utf-8")

    rows = [
        "| # | Утверждение ИИ | Тип | Что не так | Достоверность | Источник / опровержение |",
        "|---|---|---|---|---|---|",
    ]
    for index, entry in enumerate(lowered, 1):
        source = _cell_text(entry.get("source")) or _cell_text(entry.get("artifact"))
        confidence = _cell_text(entry.get("confidence"))
        rows.append(
            f"| {index} | {_cell_text(entry.get('claim'))} "
            f"| {_cell_text(entry.get('status'))} "
            f"| {_cell_text(entry.get('reason'))} "
            f"| {confidence} | {source} |"
        )
    text = _replace_first_table(template_text, "\n".join(rows))
    text = re.sub(r"- Всего находок:[^\n]*", f"- Всего находок: {len(lowered)}", text)
    if _write_artifact(run_dir / "hallucination-log.md", text, template_text, overwrite=overwrite):
        return ["hallucination-log.md"]
    return []


def _write_artifact(
    path: Path,
    text: str,
    template_text: str,
    *,
    overwrite: bool = False,
) -> bool:
    """Записать артефакт, если он ещё не заполнен (или разрешена перезапись).

    Файл считается незаполненным, если его содержимое совпадает с шаблоном:
    каркас (`scaffold-run.sh`) разворачивает шаблоны, и сборщик заполняет их
    поверх. Заполненный артефакт — не трогаем: история прогона не
    переписывается (то же правило, что в scaffold для манифеста источников).

    `overwrite=True` нужен машинному прогону (`run_pipeline`): он зовёт
    `write_run` после каждого этапа с накопленными `answers`, поэтому артефакт,
    записанный на раннем этапе (например, `brief.md` с «нет данных» на
    `intake`), должен обновиться, когда ответят роли-владельцы.

    Args:
        path: Путь файла.
        text: Новое содержимое.
        template_text: Содержимое шаблона (эталон «незаполненности»).
        overwrite: Писать поверх заполненного артефакта (машинный прогон).

    Returns:
        True, если файл записан; False, если его не трогали.
    """

    if path.exists() and not overwrite:
        current = path.read_text(encoding="utf-8")
        if current != template_text:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def _role_answer(answers: Mapping[str, Any], role: str) -> Mapping[str, Any]:
    """Взять ответ роли.

    Args:
        answers: Ответы ролей по именам.
        role: Имя роли.

    Returns:
        Ответ роли (пустой, если роли нет).
    """

    value = answers.get(role)
    return value if isinstance(value, Mapping) else {}


#: Колонки сводной таблицы гейтов (одна для validation-report и run-report).
GATE_TABLE_COLUMNS: tuple[str, ...] = (
    "Гейт",
    "Статус",
    "Проваленные пункты (id)",
    "Куда возврат",
)


def _render_gate_table(verdicts: Sequence[Mapping[str, Any]]) -> str:
    """Собрать сводную таблицу вердиктов гейтов (один источник для двух файлов).

    Args:
        verdicts: Вердикты гейтов в порядке вызовов (BA-gate ×2 — две строки).

    Returns:
        Markdown-таблица.
    """
    rows: list[list[str]] = []
    for verdict in verdicts:
        raw_missing = verdict.get("missing")
        missing = (
            ", ".join(str(item) for item in raw_missing)
            if isinstance(raw_missing, list) and raw_missing
            else "—"
        )
        rows.append(
            [
                str(verdict.get("gate") or "—"),
                str(verdict.get("status") or "—"),
                missing,
                str(verdict.get("return_to") or "") or "—",
            ]
        )
    columns = dict.fromkeys(GATE_TABLE_COLUMNS)
    return _render_table(columns, rows)


def _render_gate_debt(verdicts: Sequence[Mapping[str, Any]]) -> str:
    """Собрать блок «Долг гейта»: что не пройдено, какие пункты, куда возврат.

    Args:
        verdicts: Вердикты гейтов.

    Returns:
        Текст блока `### Долг гейта`.
    """
    failed = [verdict for verdict in verdicts if str(verdict.get("status")) == "failed"]
    lines = ["### Долг гейта", ""]
    if not failed:
        lines.append("**Долга гейта нет** — все гейты пройдены.")
        return "\n".join(lines)
    for verdict in failed:
        raw_missing = verdict.get("missing")
        missing = (
            ", ".join(str(item) for item in raw_missing)
            if isinstance(raw_missing, list) and raw_missing
            else "—"
        )
        return_to = str(verdict.get("return_to") or "") or "—"
        gate = str(verdict.get("gate") or "?")
        lines.append(
            f"- **{gate}** не пройден: провалено {missing}; возврат → {return_to}."
        )
    return "\n".join(lines)


def _gate_section_body(verdicts: Sequence[Mapping[str, Any]], with_json: bool) -> str:
    """Собрать тело раздела «Гейты»: JSON-блоки (опц.), таблица, долг.

    Args:
        verdicts: Вердикты гейтов.
        with_json: Писать ли JSON-блоки (их читает `check_run`).

    Returns:
        Тело раздела markdown.
    """
    parts: list[str] = []
    if with_json:
        for verdict in verdicts:
            body = json.dumps(verdict, ensure_ascii=False, indent=2)
            parts.append(f"```json\n{body}\n```")
    parts.append(_render_gate_table(verdicts))
    parts.append(_render_gate_debt(verdicts))
    return "\n\n".join(parts)


def _write_gate_section(
    run_dir: Path,
    gate_verdicts: Sequence[Mapping[str, Any]],
    root: Path,
    artifact: Mapping[str, Any],
    with_json: bool,
) -> list[str]:
    """Записать раздел «Гейты» поверх остальных разделов артефакта.

    Вердикты — производная от вызовов гейта, поэтому раздел перезаписывается
    даже в заполненном файле (в отличие от `_write_artifact`): иначе вердикт
    некуда положить в прогоне, где субагент уже заполнил остальной отчёт.
    Остальные разделы сохраняются.

    Args:
        run_dir: Каталог прогона.
        gate_verdicts: Вердикты гейтов в порядке вызовов.
        root: Корень репозитория (шаблон).
        artifact: Запись контракта с `recipe: gates`/`gates_table`.
        with_json: Писать ли JSON-блоки (для validation-report).

    Returns:
        Список написанных файлов.
    """
    if not gate_verdicts:
        return []
    file_name = str(artifact.get("file") or "")
    template_name = str(artifact.get("template") or "")
    anchor = str(artifact.get("anchor") or "Гейты")
    if not file_name or not template_name:
        return []
    template_path = root / TEMPLATES_DIR / template_name
    if not template_path.is_file():
        return []
    target = run_dir / file_name
    base_text = (
        target.read_text(encoding="utf-8")
        if target.is_file()
        else template_path.read_text(encoding="utf-8")
    )
    body = _gate_section_body(gate_verdicts, with_json)
    if re.search(rf"^## {re.escape(anchor)}\s*$", base_text, re.M):
        text = _replace_section_body(base_text, anchor, body)
    else:
        text = base_text.rstrip() + f"\n\n## {anchor}\n\n{body}\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return [file_name]


def write_gate_sections(
    run_dir: Path,
    gate_verdicts: Sequence[Mapping[str, Any]],
    root: Path = REPO_ROOT,
) -> list[str]:
    """Записать только §«Гейты» в артефакты сборщика (не трогая прочие).

    Для бэкфилла эталонов: `write_run` с пустыми ответами мог бы заполнить
    оставшиеся шаблонные артефакты, а бэкфилл должен менять ровно раздел
    «Гейты». Обрабатываются только артефакты с `recipe: gates`/`gates_table`.

    Args:
        run_dir: Каталог прогона.
        gate_verdicts: Вердикты гейтов в порядке вызовов.
        root: Корень репозитория (шаблоны и контракт).

    Returns:
        Список записанных файлов.
    """
    if not gate_verdicts:
        return []
    contract = load_contract(root)
    written: list[str] = []
    for artifact in contract.get("artifacts") or []:
        if not isinstance(artifact, dict):
            continue
        recipe = str(artifact.get("recipe") or "")
        if recipe not in {"gates", "gates_table"}:
            continue
        written.extend(
            _write_gate_section(
                run_dir, gate_verdicts, root, artifact, with_json=(recipe == "gates")
            )
        )
    return written


def write_run(
    run_dir: Path,
    answers: Mapping[str, Any],
    root: Path = REPO_ROOT,
    gate_verdicts: Sequence[Mapping[str, Any]] | None = None,
    *,
    overwrite: bool = False,
) -> list[str]:
    """Разложить ответы ролей по файлам прогона.

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        answers: Ответы ролей по именам из `prompts/schemas.yaml`.
        root: Корень репозитория (шаблоны и контракт).
        gate_verdicts: Вердикты гейтов в порядке вызовов (E2E-GATES-0.6); из
            них собирается раздел «Гейты» в validation-report.md и run-report.md.
        overwrite: Писать поверх уже заполненных артефактов. Машинный прогон
            (`run_pipeline`) зовёт `write_run` после каждого этапа с накопленными
            ответами, поэтому артефакт, записанный на раннем этапе, должен
            обновиться, когда ответят роли-владельцы.

    Returns:
        Список написанных файлов (пустой, если ничего не записано).
    """

    contract = load_contract(root)
    artifacts = contract.get("artifacts")
    if not isinstance(artifacts, list):
        return []

    written: list[str] = []
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            continue
        file_name = str(artifact.get("file") or "")
        template_name = str(artifact.get("template") or "")
        if not file_name or not template_name:
            continue
        template_path = root / TEMPLATES_DIR / template_name
        if not template_path.is_file():
            continue
        target = run_dir / file_name

        template_text = template_path.read_text(encoding="utf-8")
        if artifact.get("copy"):
            source = _role_answer(answers, str(artifact.get("role") or ""))
            if not source:
                continue
            payload = json.dumps(source, ensure_ascii=False, indent=2) + "\n"
            if _write_artifact(target, payload, template_text, overwrite=overwrite):
                written.append(file_name)
            continue

        if artifact.get("derived") or artifact.get("recipe"):
            recipe = str(artifact.get("recipe") or "")
            if recipe == "matrix":
                written.extend(_write_matrix(run_dir, answers, root, overwrite=overwrite))
            elif recipe == "spec":
                written.extend(_write_spec(run_dir, answers, root, overwrite=overwrite))
            elif recipe == "questions":
                written.extend(_write_questions(run_dir, answers, root, overwrite=overwrite))
            elif recipe == "kanban":
                written.extend(_write_kanban(run_dir, answers, root, overwrite=overwrite))
            elif recipe == "hallucination":
                written.extend(
                    _write_hallucination_log(run_dir, answers, root, overwrite=overwrite)
                )
            elif artifact.get("sections"):
                # Производный артефакт с секциями (validation-report.md: «Итог»/
                # «Находки» от fact-check, «Противоречия» от critic).
                text = _apply_sections(template_text, artifact, answers)
                if text != template_text and _write_artifact(
                    target, text, template_text, overwrite=overwrite
                ):
                    written.append(file_name)
            continue

        role = str(artifact.get("role") or "")
        source_field = str(artifact.get("source") or "")
        answer = _role_answer(answers, role)
        entries = answer.get(source_field)
        if not isinstance(entries, list):
            # Артефакт без таблицы, но с секциями (brief.md): секции — его
            # единственный носитель, таблицы у него нет.
            if artifact.get("sections"):
                text = _apply_sections(template_text, artifact, answers)
                if _write_artifact(target, text, template_text, overwrite=overwrite):
                    written.append(file_name)
            continue
        columns = artifact.get("columns")
        if not isinstance(columns, dict) or not columns:
            continue

        rows = [
            _render_row(entry, columns)
            for entry in sorted(
                (item for item in entries if isinstance(item, Mapping)),
                key=_sort_key,
            )
        ]
        if not rows:
            continue
        table = _render_table(columns, rows)
        text = _replace_table(
            template_text,
            str(artifact.get("anchor") or ""),
            table,
        )
        text = _apply_sections(text, artifact, answers)
        if _write_artifact(target, text, template_text, overwrite=overwrite):
            written.append(file_name)
    if gate_verdicts:
        written.extend(write_gate_sections(run_dir, gate_verdicts, root))
    return written

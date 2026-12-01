"""Проверка контракта артефактов: колонки, роли и поля ответов.

Зачем. Сборщик артефактов (`scripts/idea_to_spec/artifact_writer.py`) раскладывает
JSON-ответы ролей по файлам прогона. Он обязан писать ровно те колонки, что
объявлены в шаблонах `templates/*.md`, и брать значения из тех полей ответа
роли, что объявлены в `prompts/schemas.yaml` и в JSON-примерах промптов.

Расхождение в любую сторону — дефект:
- колонка шаблона не покрыта контрактом: сборщик её не заполнит, и `check_run`
  провалит прогон на формате, а не на содержании;
- контракт называет колонку, которой нет в шаблоне: сборщик напишет лишний
  столбец, и таблица разъедется с шаблоном;
- контракт берёт поле ответа, которого нет ни в схеме роли, ни в примере
  промпта: сборщик будет читать то, чего в ответе не бывает.

Это ровно тот класс дефектов, что уже ловит `check_cross_refs` для схем
ответов ролей, — только для артефактов. Иначе две правды: шаблоны говорят
одно, код пишет другое, и расхождение замечает только человек, читающий
прогон.

Запуск: `python3 scripts/check_artifact_contract.py` или
`make check-artifact-contract`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, cast

import yaml

from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.recipes import RECIPE_FIELDS, recipe_problems

#: Контракт артефактов.
CONTRACT_PATH = Path("prompts") / "artifact-contract.yaml"

#: Каталог шаблонов артефактов.
TEMPLATES_DIR = Path("templates")

#: Схемы ответов ролей.
SCHEMAS_PATH = Path("prompts") / "schemas.yaml"

#: Промпты ролей (JSON-пример формата ответа).
ROLES_DIR = Path("prompts") / "roles"

#: Форматы значения в ячейке.
KNOWN_FORMATS = frozenset({"text", "list", "bdd", "id_name"})

#: Рецепты ячейки: имя → поля объекта ответа, которые рецепт читает.
#:
#: Это рецепты **ячейки** (способ собрать значение одной клетки), а не
#: рецепты артефакта (способ собрать целый файл). Последние живут в
#: `idea_to_spec.recipes` — там же проверяется, что писатель их умеет.
#:
#: `risk_score` — Likelihood и Impact, из них считается риск; `persona_cell` —
#: идентификатор и имя, из них собирается `P-1 «Имя»`.
CELL_RECIPE_FIELDS: dict[str, tuple[str, ...]] = {
    "risk_score": ("likelihood", "impact"),
    "persona_cell": ("id", "name"),
    "goal_with_jobs": ("goal", "jobs"),
    # Рецепты ячеек реестра вопросов: поля строки реестра.
    "question_id": ("id",),
    "question_topic": ("topic",),
    "question_text": ("question",),
    "question_why": ("why",),
    "question_owner": ("owner",),
    "question_status": ("status",),
    "question_stage": ("stage",),
    "question_source": ("source",),
    "question_artifacts": ("artifacts",),
    "question_reopens": ("reopens",),
}

#: Поля, которые обязаны быть у объекта для каждого формата.
#:
#: `bdd` — критерий приёмки: идентификатор и три части Given/When/Then.
#: `id_name` — персона: идентификатор и имя в одной ячейке (`P-1 «Имя»`).
FORMAT_FIELDS: dict[str, tuple[str, ...]] = {
    "bdd": ("id", "given", "when", "then"),
    "id_name": ("id", "name"),
}

#: JSON-блок с примером формата ответа в промпте роли.
_JSON_BLOCK_RE = re.compile(r"```json\n(.*?)```", re.S)


def load_contract(path: Path) -> dict[str, Any]:
    """Загрузить контракт артефактов из YAML.

    Args:
        path: Путь к файлу контракта.

    Returns:
        Разобранный словарь контракта.

    Raises:
        ValueError: верхний уровень — не объект.
        yaml.YAMLError: синтаксическая ошибка YAML.
    """

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("верхний уровень контракта должен быть объектом")
    return data


def template_tables(path: Path) -> list[tuple[str, list[str]]]:
    """Собрать таблицы шаблона: якорь раздела и колонки.

    Args:
        path: Путь к шаблону.

    Returns:
        Список пар «заголовок раздела → колонки таблицы». Якорь пустой, если
        таблица стоит до первого заголовка.
    """

    anchor = ""
    tables: list[tuple[str, list[str]]] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("#"):
            anchor = line.lstrip("#").strip()
        if line.strip().startswith("|"):
            block: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index].strip())
                index += 1
            cells = [cell.strip() for cell in block[0].strip("|").split("|")]
            tables.append((anchor, cells))
            continue
        index += 1
    return tables


def _normalize(column: str) -> str:
    """Нормализовать колонку: без пробелов, в нижнем регистре.

    Args:
        column: Текст колонки.

    Returns:
        Сравнимый вид колонки.
    """

    return re.sub(r"[\s*]+", "", column.lower())


def _prompt_example(root: Path, role: str) -> dict[str, Any] | None:
    """Извлечь JSON-пример формата ответа роли.

    Args:
        root: Корень репозитория.
        role: Роль (`system-analyst`, ...).

    Returns:
        Разобранный пример или None, если его нет.
    """

    path = root / ROLES_DIR / f"{role}.md"
    if not path.is_file():
        return None
    blocks = _JSON_BLOCK_RE.findall(path.read_text(encoding="utf-8"))
    if not blocks:
        return None
    try:
        parsed = json.loads(blocks[0])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _schema_fields(root: Path) -> dict[str, set[str]]:
    """Собрать поля верхнего уровня ответа каждой роли.

    Args:
        root: Корень репозитория.

    Returns:
        Отображение «роль → множество полей верхнего уровня». Пусто, если файла
        схем нет: проверка не имеет права падать на отсутствии необязательного
        источника (сам факт отсутствия сообщает вызывающий код).
    """

    path = root / SCHEMAS_PATH
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return {}
    roles = data.get("roles") if isinstance(data, dict) else None
    result: dict[str, set[str]] = {}
    if not isinstance(roles, dict):
        return result
    for role, spec in roles.items():
        fields = spec.get("fields") if isinstance(spec, dict) else None
        if isinstance(fields, dict):
            result[str(role)] = set(fields)
    return result


def _column_source(column: Any) -> tuple[str | None, str, str | None]:
    """Разобрать описание источника значения колонки.

    Args:
        column: Значение из `columns` контракта.

    Returns:
        Кортеж `(путь, формат, рецепт)`. Ровно один из `путь`/`рецепт` задан.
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


def _resolve(container: object, path: str) -> tuple[bool, object]:
    """Разрешить путь в объекте ответа роли.

    Args:
        container: Объект, в котором ищется путь.
        path: Путь через точку (`acceptance_criteria.0.given`).

    Returns:
        Пара «найдено ли значение, значение». Значение — None, если путь не
        разрешился.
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


def _check_section_recipes(
    artifact: dict[str, Any],
    file_name: str,
    schema_fields: dict[str, set[str]],
) -> list[str]:
    """Проверить рецепты секций артефакта.

    Зачем отдельная проверка. Рецепты секций объявляются внутри `sections`
    записи контракта — это третий уровень вложенности после рецепта
    артефакта и рецепта ячейки. Раньше они не сверялись ни с чем, и
    `_apply_sections` игнорировал неизвестное имя молча: раздел оставался
    шаблонным, а прогон выглядел собранным (F048). Тот же класс тихого
    пропуска, что F045, — на уровень глубже.

    Args:
        artifact: Запись контракта.
        file_name: Имя файла артефакта (для сообщений).
        schema_fields: Поля верхнего уровня ответа каждой роли.

    Returns:
        Список проблем (пустой, если рецепты секций согласованы).
    """

    problems: list[str] = []
    sections = artifact.get("sections")
    if not isinstance(sections, list):
        return problems

    for index, raw_section in enumerate(sections):
        if not isinstance(raw_section, dict):
            problems.append(f"{file_name}: sections[{index}] не объект")
            continue
        section = cast(dict[str, Any], raw_section)
        recipe = str(section.get("recipe") or "")
        if not recipe:
            problems.append(f"{file_name}: sections[{index}] без рецепта")
            continue

        for recipe_problem in recipe_problems(recipe):
            problems.append(f"{file_name}: раздел {index}: {recipe_problem}")

        # Рецепт читает поля ответа роли — они должны быть объявлены в схеме
        # этой роли, иначе писатель прочитает то, чего в ответе не бывает.
        role = str(section.get("role") or "")
        declared = schema_fields.get(role)
        if declared is None:
            problems.append(
                f"{file_name}: раздел {index}: рецепт «{recipe}» ссылается на роль "
                f"«{role}», которой нет в схемах ответов"
            )
            continue
        for required in RECIPE_FIELDS.get(recipe, ()):
            if required not in declared:
                problems.append(
                    f"{file_name}: раздел {index}: рецепт «{recipe}» читает поле "
                    f"«{required}», которого нет в ответе роли «{role}»"
                )
    return problems


def check_artifact(
    artifact: dict[str, Any],
    root: Path,
    schema_fields: dict[str, set[str]],
) -> list[str]:
    """Проверить одну запись контракта.

    Args:
        artifact: Запись контракта.
        root: Корень репозитория.
        schema_fields: Поля верхнего уровня ответа каждой роли.

    Returns:
        Список проблем (пустой, если запись согласована).
    """

    problems: list[str] = []
    file_name = str(artifact.get("file") or "")
    template_name = str(artifact.get("template") or "")
    role = str(artifact.get("role") or "")
    anchor = str(artifact.get("anchor") or "")
    source = str(artifact.get("source") or "")
    columns = artifact.get("columns")

    if not file_name:
        problems.append("артефакт: не указано имя файла")
        return problems
    if not template_name:
        problems.append(f"{file_name}: не указан шаблон")

    copy = bool(artifact.get("copy"))
    artifact_recipe = str(artifact.get("recipe") or "")
    derived = bool(artifact.get("derived"))

    # Рецепт: объявлен ли он и умеет ли его писатель. Имя рецепта — часть
    # контракта, поэтому проверяется здесь, а не внутри писателя: иначе
    # расхождение заметит только человек, читающий прогон (F045).
    if artifact_recipe:
        for recipe_problem in recipe_problems(artifact_recipe):
            problems.append(f"{file_name}: {recipe_problem}")

    # Рецепты СЕКЦИЙ — тот же реестр, другой уровень вложенности. Раньше они
    # не сверялись ни с чем, и `_apply_sections` игнорировал неизвестное имя
    # молча: раздел оставался шаблонным, а прогон выглядел собранным (F048).
    problems.extend(_check_section_recipes(artifact, file_name, schema_fields))

    # Копия ответа роли (plan.json) — целиком, без разбора колонок.
    if copy:
        if not role:
            problems.append(f"{file_name}: не указана роль-источник")
        return problems

    # Производный артефакт (матрица, реестр вопросов, спецификация)
    # собирается не из ответа роли, а из других артефактов: роль-источник
    # у него нет, и колонки таблиц у него тоже нет — у него разделы.
    if not derived and not artifact_recipe and not role:
        problems.append(f"{file_name}: не указана роль-источник")
    if not derived and not isinstance(columns, dict):
        problems.append(f"{file_name}: пустое описание колонок")
        return problems
    if derived:
        sections = artifact.get("sections")
        has_sections = isinstance(sections, list) and bool(sections)
        if not has_sections and not columns:
            problems.append(f"{file_name}: у производного артефакта нет ни колонок, ни разделов")
        return problems
    if not isinstance(columns, dict) or not columns:
        problems.append(f"{file_name}: пустое описание колонок")
        return problems

    # Шаблон: колонки таблицы обязаны совпадать с описанными.
    if template_name:
        template_path = root / TEMPLATES_DIR / template_name
        if not template_path.is_file():
            problems.append(f"{file_name}: шаблон {template_name} не найден")
        else:
            tables = template_tables(template_path)
            match = next(
                (cols for name, cols in tables if _normalize(name) == _normalize(anchor)),
                None,
            )
            if match is None:
                available = ", ".join(sorted({name for name, _ in tables})) or "нет таблиц"
                problems.append(
                    f"{file_name}: в шаблоне {template_name} нет раздела «{anchor}» "
                    f"(есть: {available})"
                )
            else:
                template_columns = {_normalize(col) for col in match}
                contract_columns = {_normalize(col) for col in columns}
                missing = sorted(template_columns - contract_columns)
                extra = sorted(contract_columns - template_columns)
                if missing:
                    problems.append(
                        f"{file_name}: колонки шаблона не покрыты контрактом: " + ", ".join(missing)
                    )
                if extra:
                    problems.append(
                        f"{file_name}: контракт называет колонки, которых нет в "
                        f"шаблоне {template_name}: " + ", ".join(extra)
                    )

    # Роль: поле-источник должно быть объявлено в схеме ответа.
    if role and source:
        declared = schema_fields.get(role)
        if declared is None:
            problems.append(f"{file_name}: роли «{role}» нет в {SCHEMAS_PATH.as_posix()}")
        elif source not in declared:
            problems.append(
                f"{file_name}: поле ответа «{source}» не объявлено в схеме роли «{role}»"
            )

    # Форматы и пути: путь обязан существовать в примере ответа роли.
    example = _prompt_example(root, role) if role else None
    if example is not None and source:
        sample = example.get(source)
        if sample is None:
            problems.append(f"{file_name}: в примере ответа роли «{role}» нет поля «{source}»")
        elif isinstance(sample, list) and sample:
            first = sample[0]
            if isinstance(first, dict):
                for column, description in columns.items():
                    column_path, column_format, column_recipe = _column_source(description)
                    if column_format not in KNOWN_FORMATS:
                        problems.append(
                            f"{file_name}: неизвестный формат «{column_format}» "
                            f"для колонки «{column}»"
                        )
                    if column_path is None or column_recipe is not None:
                        # Рецепт читает поля объекта — они тоже должны быть объявлены.
                        for required in CELL_RECIPE_FIELDS.get(column_recipe or "", ()):
                            if required not in first:
                                problems.append(
                                    f"{file_name}: рецепт «{column_recipe}» читает поле «{required}», "
                                    f"которого нет в объекте «{source}[]» ответа роли «{role}»"
                                )
                        continue
                    found, value = _resolve(first, column_path)
                    if not found:
                        problems.append(
                            f"{file_name}: путь «{column_path}» не разрешается в объекте "
                            f"«{source}[]» ответа роли «{role}»"
                        )
                        continue
                    # Формат читает поля объекта: они тоже должны быть объявлены.
                    if isinstance(value, dict):
                        for required in FORMAT_FIELDS.get(column_format, ()):
                            if required not in value:
                                problems.append(
                                    f"{file_name}: формат «{column_format}» читает поле «{required}», "
                                    f"которого нет в объекте «{source}[]» ответа роли «{role}»"
                                )
    return problems


def check_all(root: Path = REPO_ROOT) -> list[str]:
    """Проверить контракт артефактов целиком.

    Args:
        root: Корень репозитория.

    Returns:
        Список проблем (пустой, если контракт согласован).
    """

    path = root / CONTRACT_PATH
    if not path.is_file():
        return [f"нет файла контракта {CONTRACT_PATH.as_posix()}"]
    try:
        contract = load_contract(path)
    except (OSError, ValueError, yaml.YAMLError) as error:
        return [f"{CONTRACT_PATH.as_posix()}: не читается ({error})"]
    artifacts = contract.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        return [f"{CONTRACT_PATH.as_posix()}: пустой список артефактов"]

    schema_fields = _schema_fields(root)
    problems: list[str] = []
    seen: set[str] = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            problems.append(f"{CONTRACT_PATH.as_posix()}: запись артефакта — не объект")
            continue
        name = str(artifact.get("file") or "")
        if name in seen:
            problems.append(f"{CONTRACT_PATH.as_posix()}: артефакт «{name}» описан дважды")
        seen.add(name)
        problems.extend(check_artifact(artifact, root, schema_fields))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Проверить контракт артефактов.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — контракт согласован; 1 — есть проблемы; 2 — неверные аргументы.
    """

    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)

    try:
        problems = check_all(REPO_ROOT)
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"check-artifact-contract: FAILED — {error}", file=sys.stderr)
        return 1

    if problems:
        print("check-artifact-contract: FAILED")
        for problem in problems:
            print(f"  {problem}")
        return 1

    print("check-artifact-contract: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Проверка внутренней согласованности прогона `output/<run-id>/`.

Читает артефакты прогона и проверяет структурные инварианты, которые не
ловятся рендером диаграмм и eval ролей:

- каждый `FR-*` ссылается на существующий `BR-*`;
- lifecycle требования корректен, если в таблице есть lifecycle-колонки
  (статус, владелец, риск, версия) — проверки условны, старый формат
  прогонов принимается;
- каждый `FR-*` ссылается хотя бы на один `AC-*` или `NFR-*`;
- каждый `BR-*` покрыт требованием `FR-*` или строкой traceability;
- каждый `J-*` ссылается на существующую персону `P-*`;
- каждый `UC-*` трассируется до `J-*` (в своей строке или в `jtbd.md`);
- узлы диаграмм (`P-/J-/UC-/BR-/FR-/NFR-/R-`) существуют в артефактах;
- traceability-matrix покрывает все `BR-*` и `FR-*`;
- в traceability-matrix у каждого `FR-*` есть задача `T-*` и статус
  покрытия — если матрица в новом формате (P4); старый формат без этих
  колонок принимается, как и в lifecycle-проверках;
- статус покрытия `implemented`/`verified` подтверждён колонкой
  «Коммит / тест»: пустая ячейка или прочерк при таком статусе — проблема
  (P7). У `draft`/`approved` доказательства ещё нет, и это норма;
- `plan.json` (ответ Project Manager) согласован с матрицей: колонка задачи
  есть — план обязателен, его `T-*` совпадают со ссылками матрицы, а
  `requirement_refs` ссылаются на существующие требования (P1);
- реестр вопросов между этапами (P3): у снятого вопроса есть тема, этап,
  источник и существующие артефакты; повтор темы закрытого вопроса —
  только через `Переоткрывает: Q-n: причина`; `[HYPOTHESIS: Q-n]` при
  закрытом вопросе и ссылка на отсутствующий `Q-n` — дефекты. Старый
  формат без новых колонок проверяется по прежним правилам.
- шапка провенанса (PFA-2.1) у нового прогона (`sources/` есть): без
  неё — предупреждение (не фатал, stderr); старые прогоны без `sources/`
  пропускаются.

Запуск: `python3 scripts/check_run.py output/auto-002` или
`make check-run RUN=auto-002`.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

import yaml

#: Корень репозитория: `itsf_taskhub` лежит рядом со `scripts/`, а не в нём.
_REPO_DIR = str(Path(__file__).resolve().parent.parent)
if _REPO_DIR not in sys.path:
    sys.path.insert(0, _REPO_DIR)

#: Корень репозитория как путь: нужен, чтобы читать контракт и шаблоны.
_REPO_ROOT_PATH = Path(_REPO_DIR)

from idea_to_spec.gate_checklists import (  # noqa: E402
    extract_gate_payloads,
    validate_gate_payload,
)
from idea_to_spec.json_output import emit  # noqa: E402
from idea_to_spec.provenance import has_provenance_header  # noqa: E402
from itsf_taskhub import plan_problems  # noqa: E402

#: Контракт артефактов: он объявляет, кто пишет артефакт (`producer`) и какой
#: шаблон у него. Читается один раз на прогон — контракт маленький.
CONTRACT_PATH = Path("prompts") / "artifact-contract.yaml"
TEMPLATES_DIR = Path("templates")

#: Регулярки идентификаторов семейств артефактов.
ID_PATTERNS: dict[str, re.Pattern[str]] = {
    "P": re.compile(r"\bP-\d+\b"),
    "J": re.compile(r"\bJ-\d+\b"),
    "UC": re.compile(r"\bUC-\d+\b"),
    "BR": re.compile(r"\bBR-\d+\b"),
    "FR": re.compile(r"\bFR-\d+\b"),
    "NFR": re.compile(r"\bNFR-\d+\b"),
    "R": re.compile(r"\bR-\d+\b"),
}

#: Файл-источник определений для каждого семейства.
ARTIFACT_FILES: dict[str, str] = {
    "P": "personas.md",
    "J": "jtbd.md",
    "UC": "use-cases.md",
    "BR": "business-requirements.md",
    "FR": "functional-requirements.md",
    "NFR": "nonfunctional-requirements.md",
    "R": "risk-register.md",
}

#: Семейства, которые могут встречаться в диаграммах-источниках.
DIAGRAM_FAMILIES: tuple[str, ...] = ("P", "J", "UC", "BR", "FR", "NFR", "R")

#: Допустимые значения статуса требования (жизненный цикл, P1).
VALID_STATUSES: frozenset[str] = frozenset(
    {"draft", "approved", "implemented", "verified", "superseded"}
)
#: Допустимые значения риска требования (P1).
VALID_RISKS: frozenset[str] = frozenset({"low", "medium", "high"})
#: Регулярка идентификатора критерия приёмки.
AC_RE: re.Pattern[str] = re.compile(r"\bAC-\d+\b")
#: Регулярка идентификатора нефункционального требования.
NFR_RE: re.Pattern[str] = re.compile(r"\bNFR-\d+\b")
#: Заголовки lifecycle-колонок в разных вариантах шапки FR-таблицы.
#: Совпадение ищется по нормализованному (без пробелов) виду заголовка.
_STATUS_HEADERS = frozenset({"статус", "status"})
_OWNER_HEADERS = frozenset({"владелец", "owner"})
_RISK_HEADERS = frozenset({"риск", "risk"})
_VERSION_HEADERS = frozenset({"версия", "version"})
#: Заголовки колонки задачи в traceability-матрице (P4, формат «Задача (T-*)»).
_TASK_HEADERS = frozenset({"задача(t-*)", "задача", "task(t-*)", "task", "tasks"})
#: Регулярка идентификатора задачи проекта.
TASK_ID_RE: re.Pattern[str] = re.compile(r"\bT-\d+\b")
#: Заголовки колонки доказательства покрытия в traceability-матрице (P7).
_EVIDENCE_HEADERS = frozenset({"коммит/тест", "тест/коммит", "commit/test", "commit", "коммит"})
#: Статусы, которые обязаны быть подтверждены ссылкой на коммит или тест.
EVIDENCE_REQUIRED_STATUSES: frozenset[str] = frozenset({"implemented", "verified"})
#: Значения ячейки «Коммит / тест», означающие «доказательства нет».
EMPTY_EVIDENCE: frozenset[str] = frozenset({"", "—", "-", "–", "n/a", "na", "нет", "tbd"})
#: Заголовки колонки `test_id` в матрице трассировки (QUAL-0.1).
_TEST_ID_HEADERS = frozenset({"test_id", "test-id", "testid", "тестid", "тестид"})
#: Заголовки колонки с критерием приёмки в формате BDD.
_BDD_HEADERS = frozenset(
    {
        "критерийприёмки(bdd)",
        "критерийприемки(bdd)",
        "критерийприёмки",
        "acceptancecriteria(bdd)",
        "acceptancecriteria",
    }
)
#: Маркеры формата Given / When / Then в критерии приёмки.
BDD_MARKERS: tuple[str, ...] = ("Given", "When", "Then")
#: Заголовки колонки с мерой и порогом NFR.
_MEASURE_HEADERS = frozenset({"мера/порог", "мера", "порог", "measure", "threshold"})
#: Заголовки колонки с методом проверки NFR.
_METHOD_HEADERS = frozenset({"методпроверки", "какпроверяем", "method"})
#: Заголовки колонки с негативным сценарием приёмки.
_NEGATIVE_AC_HEADERS = frozenset(
    {
        "негативныйсценарий(bdd)",
        "негативныйсценарий",
        "negativeacceptancecriteria",
        "negativeacceptancecriteria(bdd)",
    }
)
#: Стоп-слова, которые делают критерий приёмки непроверяемым.
VAGUE_WORDS: tuple[str, ...] = (
    "быстро",
    "удобно",
    "правильно",
    "качественно",
    "эффективно",
    "надёжно",
)
#: Заголовки колонки статуса ADR.
_ADR_STATUS_HEADERS = frozenset({"статус", "status"})
#: Заголовки колонки рассмотренных альтернатив ADR.
_ADR_ALT_HEADERS = frozenset(
    {
        "рассмотренныеальтернативы(pros/cons)",
        "рассмотренныеальтернативы",
        "альтернативы",
        "alternatives",
    }
)
#: Заголовки колонки последствий ADR.
_ADR_CONS_HEADERS = frozenset({"последствия", "consequences"})
#: Допустимые статусы ADR.
VALID_ADR_STATUSES = frozenset({"proposed", "accepted", "deprecated", "superseded"})
#: Признаки того, что требование затрагивает персональные данные.
PDN_MARKERS: tuple[str, ...] = (
    "персональн",
    "ПДн",
    "фИО",
    "данные клиент",
    "данные пользовател",
    "e-mail",
    "email",
    "телефон",
)
#: Маркеры незаполненного шаблона раздела spec.md §6.
EMPTY_SECTION_MARKERS: tuple[str, ...] = ("Какие данные, персональные ли", "перечислить таблицы")


def _normalize_header(text: str) -> str:
    """Нормализовать заголовок колонки: нижний регистр, без пробелов.

    Args:
        text: Исходный заголовок.

    Returns:
        Нормализованный заголовок.
    """
    return text.strip().lower().replace(" ", "")


def _column_index(header: list[str], names: frozenset[str]) -> int | None:
    """Найти индекс колонки по одному из возможных заголовков.

    Args:
        header: Ячейки строки-шапки.
        names: Множество допустимых нормализованных заголовков.

    Returns:
        Индекс колонки или ``None``, если такой колонки нет.
    """
    for index, cell in enumerate(header):
        if _normalize_header(cell) in names:
            return index
    return None


def _find_header(rows: list[list[str]]) -> list[str] | None:
    """Найти строку-шапку таблицы требований.

    Args:
        rows: Разобранные строки таблиц.

    Returns:
        Ячейки шапки или ``None``, если шапка не найдена.
    """
    for cells in rows:
        if not cells:
            continue
        first = _normalize_header(cells[0])
        if first in {"id", "ид"}:
            return cells
    return None


def _matrix_header(rows: list[list[str]]) -> list[str] | None:
    """Найти строку-шапку traceability-матрицы.

    В матрице первая колонка — бизнес-цель, а не `ID`, поэтому `_find_header`
    её не находит. Шапка опознаётся по колонке «Требование».

    Args:
        rows: Разобранные строки таблиц.

    Returns:
        Ячейки шапки или ``None``, если матрица не найдена.
    """
    for cells in rows:
        if not cells:
            continue
        normalized = [_normalize_header(cell) for cell in cells]
        if "требование" in normalized or "requirement" in normalized:
            return cells
    return None


def _read(path: Path) -> str:
    """Прочитать файл в UTF-8 (пустая строка, если файла нет).

    Args:
        path: Путь к файлу.

    Returns:
        Содержимое файла или пустая строка.
    """
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def _defined(text: str, family: str) -> set[str]:
    """Собрать все ID семейства, встречающиеся в тексте.

    Args:
        text: Текст артефакта.
        family: Семейство идентификаторов (P, J, UC, BR, ...).

    Returns:
        Множество найденных ID.
    """
    return set(ID_PATTERNS[family].findall(text))


def _rows(text: str) -> list[list[str]]:
    """Разобрать markdown-таблицы в список строк ячеек.

    Args:
        text: Текст артефакта.

    Returns:
        Список строк таблиц; каждая строка — список ячеек.
    """
    rows: list[list[str]] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows


def _check_fr_sources(text: str, br_defined: set[str], problems: list[str]) -> None:
    """Каждый FR-* ссылается на существующий BR-*."""
    for cells in _rows(text):
        if not cells:
            continue
        match = re.match(r"FR-\d+", cells[0])
        if match is None:
            continue
        fr = match.group(0)
        refs = ID_PATTERNS["BR"].findall(" | ".join(cells))
        if not refs:
            problems.append(f"{fr}: нет источника BR-* в functional-requirements.md")
            continue
        for ref in refs:
            if ref not in br_defined:
                problems.append(f"{fr}: источник {ref} не определён в business-requirements.md")


def _check_fr_lifecycle(text: str, problems: list[str]) -> None:
    """Проверить lifecycle-поля требования: статус, владелец, риск, версия.

    Проверки условны: если в шапке таблицы нет lifecycle-колонок (старый
    формат прогонов), они пропускаются. Это позволяет менять формат
    постепенно, не ломая уже записанные прогоны.

    Args:
        text: Текст `functional-requirements.md`.
        problems: Список накопленных проблем (дополняется на месте).
    """
    rows = _rows(text)
    header = _find_header(rows)
    if header is None:
        return
    status_at = _column_index(header, _STATUS_HEADERS)
    owner_at = _column_index(header, _OWNER_HEADERS)
    risk_at = _column_index(header, _RISK_HEADERS)
    version_at = _column_index(header, _VERSION_HEADERS)
    bdd_at = _column_index(header, _BDD_HEADERS)
    if status_at is None and owner_at is None and risk_at is None and version_at is None:
        return

    for cells in rows:
        if not cells:
            continue
        match = re.match(r"FR-\d+", cells[0])
        if match is None:
            continue
        fr = match.group(0)
        risk = ""
        if risk_at is not None and risk_at < len(cells):
            risk = cells[risk_at].strip().lower()

        if status_at is not None and status_at < len(cells):
            status = cells[status_at].strip().lower()
            if status and status not in VALID_STATUSES:
                allowed = ", ".join(sorted(VALID_STATUSES))
                problems.append(f"{fr}: недопустимый статус «{status}» (допустимо: {allowed})")

        if owner_at is not None and owner_at < len(cells) and not cells[owner_at].strip():
            problems.append(f"{fr}: не указан владелец (требование не готово по DoR)")

        if risk_at is not None and risk_at < len(cells):
            if risk and risk not in VALID_RISKS:
                allowed = ", ".join(sorted(VALID_RISKS))
                problems.append(f"{fr}: недопустимый риск «{risk}» (допустимо: {allowed})")
            elif risk == "high" and not AC_RE.search(" | ".join(cells)):
                problems.append(f"{fr}: высокий риск, но не указан критерий приёмки (AC-*)")

        if version_at is not None and version_at < len(cells):
            version = cells[version_at].strip()
            if version and not version.isdigit():
                problems.append(f"{fr}: версия «{version}» не является целым числом")

        if bdd_at is not None and bdd_at < len(cells) and risk == "high":
            criteria = cells[bdd_at]
            missing = [marker for marker in BDD_MARKERS if marker not in criteria]
            if missing:
                problems.append(
                    f"{fr}: высокий риск, но критерий приёмки не в формате BDD "
                    f"(нет маркеров: {', '.join(missing)})"
                )


def _check_fr_criteria(text: str, problems: list[str]) -> None:
    """Каждое FR-* ссылается хотя бы на один критерий приёмки (AC) или NFR.

    Требование без критерия проверки нечем принять — это нарушение DoR.

    Args:
        text: Текст `functional-requirements.md`.
        problems: Список накопленных проблем (дополняется на месте).
    """
    for cells in _rows(text):
        if not cells:
            continue
        match = re.match(r"FR-\d+", cells[0])
        if match is None:
            continue
        fr = match.group(0)
        joined = " | ".join(cells)
        if not (AC_RE.search(joined) or NFR_RE.search(joined)):
            problems.append(f"{fr}: нет критерия приёмки (AC-*) и нет ссылки на NFR-*")


def _check_br_coverage(fr_text: str, br_text: str, trac_text: str, problems: list[str]) -> None:
    """Каждое BR-* покрыто требованием FR-* или строкой traceability.

    Бизнес-требование может быть нефункциональным по природе (тогда его
    закрывает NFR, а BR-* попадает в traceability отдельной строкой) — это
    легитимный путь покрытия.

    Args:
        fr_text: Текст `functional-requirements.md`.
        br_text: Текст `business-requirements.md`.
        trac_text: Текст `traceability-matrix.md`.
        problems: Список накопленных проблем (дополняется на месте).
    """
    covered: set[str] = set()
    for cells in _rows(fr_text):
        if not cells:
            continue
        if re.match(r"FR-\d+", cells[0]) is None:
            continue
        covered |= set(ID_PATTERNS["BR"].findall(" | ".join(cells)))

    for cells in _rows(br_text):
        if not cells:
            continue
        match = re.match(r"BR-\d+", cells[0])
        if match is None:
            continue
        br = match.group(0)
        if br in covered:
            continue
        if br in trac_text:
            continue
        problems.append(f"{br}: не покрыт ни одним FR-* и не отражён в traceability-matrix.md")


def _check_j_persons(text: str, p_defined: set[str], problems: list[str]) -> None:
    """Каждый J-* ссылается на существующую персону P-*."""
    for cells in _rows(text):
        if not cells:
            continue
        match = re.match(r"J-\d+", cells[0])
        if match is None:
            continue
        j = match.group(0)
        refs = ID_PATTERNS["P"].findall(" | ".join(cells))
        if not refs:
            problems.append(f"{j}: нет ссылки на персону P-* в jtbd.md")
            continue
        for ref in refs:
            if ref not in p_defined:
                problems.append(f"{j}: персона {ref} не определена в personas.md")


def _check_uc_trace(uc_text: str, jtbd_text: str, j_defined: set[str], problems: list[str]) -> None:
    """Каждый UC-* трассируется до J-* (в строке UC или в jtbd.md)."""
    for cells in _rows(uc_text):
        if not cells:
            continue
        match = re.match(r"UC-\d+", cells[0])
        if match is None:
            continue
        uc = match.group(0)
        refs = ID_PATTERNS["J"].findall(" | ".join(cells))
        if not refs:
            if uc not in jtbd_text:
                problems.append(f"{uc}: не трассируется до J-* (ни в use-cases.md, ни в jtbd.md)")
            continue
        for ref in refs:
            if ref not in j_defined:
                problems.append(f"{uc}: трассируется в {ref}, которого нет в jtbd.md")


def _check_diagrams(diagrams: Path, defined: dict[str, set[str]], problems: list[str]) -> None:
    """Узлы диаграмм ссылаются только на определённые ID."""
    if not diagrams.is_dir():
        return
    for path in sorted(diagrams.glob("*.mmd")):
        text = path.read_text(encoding="utf-8")
        for family in DIAGRAM_FAMILIES:
            for ref in ID_PATTERNS[family].findall(text):
                if ref not in defined[family]:
                    problems.append(f"{path.name}: узел {ref} не найден в {ARTIFACT_FILES[family]}")


def _check_traceability(trac_text: str, defined: dict[str, set[str]], problems: list[str]) -> None:
    """Traceability-matrix покрывает все BR-* и FR-*."""
    if not trac_text.strip():
        problems.append("traceability-matrix.md отсутствует или пуст")
        return
    for family in ("BR", "FR"):
        for ref in sorted(defined[family]):
            if ref not in trac_text:
                problems.append(f"{ref}: не покрыт в traceability-matrix.md")


def _check_task_traceability(
    trac_text: str, fr_defined: set[str], problems: list[str]
) -> None:
    """Каждое требование привязано к задаче `T-*` и имеет статус покрытия (P4).

    Зачем. Матрица без задач отвечает «зачем требование», но не «кто его
    делает и в каком оно состоянии»: `FR-*` мог быть покрыт строкой, где нет
    ни задачи, ни статуса, и прогон проходил гейт. Теперь такая строка —
    проблема.

    Проверка условна по формату: если в шапке матрицы нет колонки задачи
    (демо-прогоны 2026-11), она пропускается — тот же приём, что у
    lifecycle-колонок в `_check_fr_lifecycle`.

    Колонка «Коммит / тест» здесь не требуется: на этапе плана коммита ещё нет,
    а статус покрытия проверяем уже на планировании. Обязательность ссылки при
    статусе `implemented`/`verified` проверяет `_check_evidence` (P7).

    Args:
        trac_text: Текст `traceability-matrix.md`.
        fr_defined: Идентификаторы `FR-*`, определённые в требованиях.
        problems: Список накопленных проблем (дополняется на месте).
    """
    rows = _rows(trac_text)
    header = _matrix_header(rows)
    if header is None:
        return
    task_at = _column_index(header, _TASK_HEADERS)
    if task_at is None:
        return
    status_at = _column_index(header, _STATUS_HEADERS)
    if status_at is None:
        problems.append(
            "traceability-matrix.md: есть колонка задачи (T-*), но нет колонки "
            "«Статус» — состояние покрытия требования не проверить"
        )
        return

    covered: set[str] = set()
    for cells in rows:
        if not cells or cells is header:
            continue
        refs = list(dict.fromkeys(ID_PATTERNS["FR"].findall(" | ".join(cells))))
        if not refs:
            continue
        task = cells[task_at].strip() if task_at < len(cells) else ""
        status = cells[status_at].strip().lower() if status_at < len(cells) else ""
        for fr in refs:
            covered.add(fr)
            if TASK_ID_RE.search(task) is None:
                problems.append(
                    f"{fr}: в traceability-matrix.md нет задачи (T-*) — "
                    "требование не привязано к работе"
                )
            if not status:
                problems.append(f"{fr}: в traceability-matrix.md не указан статус покрытия")
            elif status not in VALID_STATUSES:
                allowed = ", ".join(sorted(VALID_STATUSES))
                problems.append(
                    f"{fr}: недопустимый статус «{status}» в traceability-matrix.md "
                    f"(допустимо: {allowed})"
                )

    for fr in sorted(fr_defined & set(ID_PATTERNS["FR"].findall(trac_text))):
        if fr not in covered:
            problems.append(
                f"{fr}: упомянут в traceability-matrix.md без строки с задачей (T-*) и статусом"
            )


def _check_evidence(trac_text: str, problems: list[str]) -> None:
    """Статус `implemented`/`verified` подтверждён ссылкой на коммит или тест (P7).

    Зачем. Колонка «Коммит / тест» объявлена шаблоном матрицы, но ничем не
    проверялась: статус можно было поднять до `implemented`, оставив ячейку
    пустой или с прочерком, и прогон оставался «согласованным». Расхождение
    дорогое: по матрице принимают решение, что работа сделана, а доказательства
    покрытия в ней нет.

    Проверка условна по формату, как lifecycle (P1) и задачи (P4): нет колонки
    «Коммит / тест» или нет колонки статуса — проверять нечего, прогоны старого
    формата принимаются. Пустая ячейка у `draft`/`approved` — норма: на этапе
    плана доказательства ещё нет. Заполненная ячейка у `draft` тоже не проблема:
    тест мог быть написан раньше реализации.

    Что проверка **не** делает: она не резолвит коммит в git и не проверяет
    существование файла теста. Это отдельный гейт с доступом к репозиторию
    проекта: `make check-links REPO=<path>` (report-only, см.
    `scripts/check_links.py`).

    Args:
        trac_text: Текст `traceability-matrix.md`.
        problems: Список накопленных проблем (дополняется на месте).
    """
    rows = _rows(trac_text)
    header = _matrix_header(rows)
    if header is None:
        return
    evidence_at = _column_index(header, _EVIDENCE_HEADERS)
    if evidence_at is None:
        return
    status_at = _column_index(header, _STATUS_HEADERS)
    if status_at is None:
        # Отсутствие статуса — своя проблема, её сообщает _check_task_traceability.
        return

    for cells in rows:
        if not cells or cells is header:
            continue
        refs = list(dict.fromkeys(ID_PATTERNS["FR"].findall(" | ".join(cells))))
        if not refs:
            continue
        status = cells[status_at].strip().lower() if status_at < len(cells) else ""
        if status not in EVIDENCE_REQUIRED_STATUSES:
            continue
        evidence = cells[evidence_at].strip() if evidence_at < len(cells) else ""
        if evidence.lower() in EMPTY_EVIDENCE:
            for fr in refs:
                problems.append(
                    f"{fr}: статус «{status}» в traceability-matrix.md без ссылки на "
                    "коммит или тест — покрытие не подтверждено"
                )


def _check_test_id(trac_text: str, problems: list[str]) -> None:
    """Статус `implemented`/`verified` подтверждён `test_id` в матрице (QUAL-0.1).

    Зачем. Матрица трассировки знает ссылку «Коммит / тест», но не знает
    машинного `test_id`: статус `implemented` держится на слове роли. Колонка
    `test_id` связывает требование со скелетом теста (`scripts/ac_to_tests.py`);
    пустой `test_id` при `implemented`/`verified` — проблема.

    Проверка условна по формату: нет колонки `test_id` (старые прогоны) —
    проверять нечего, прогон принимается. Существование файла теста — отдельный
    гейт `make check-links REPO=<path>`.

    Args:
        trac_text: Текст `traceability-matrix.md`.
        problems: Список накопленных проблем (дополняется на месте).
    """
    rows = _rows(trac_text)
    header = _matrix_header(rows)
    if header is None:
        return
    test_id_at = _column_index(header, _TEST_ID_HEADERS)
    if test_id_at is None:
        return
    status_at = _column_index(header, _STATUS_HEADERS)
    if status_at is None:
        # Отсутствие статуса — своя проблема, её сообщает _check_task_traceability.
        return

    for cells in rows:
        if not cells or cells is header:
            continue
        refs = list(dict.fromkeys(ID_PATTERNS["FR"].findall(" | ".join(cells))))
        if not refs:
            continue
        status = cells[status_at].strip().lower() if status_at < len(cells) else ""
        if status not in EVIDENCE_REQUIRED_STATUSES:
            continue
        test_id = cells[test_id_at].strip() if test_id_at < len(cells) else ""
        if test_id.lower() in EMPTY_EVIDENCE:
            for fr in refs:
                problems.append(
                    f"{fr}: статус «{status}» в traceability-matrix.md без test_id — "
                    "тест не указан"
                )


def _check_plan(
    run_dir: Path,
    trac_text: str,
    defined: dict[str, set[str]],
    problems: list[str],
) -> None:
    """`plan.json` существует и согласован с матрицей трассировки (P1).

    Зачем. Матрица ссылается на задачи `T-*`, но сами задачи до P1 жили только
    в ответе роли: проверить, что `T-4` из матрицы вообще есть в плане, было
    нечем. План без оценки или со ссылкой на несуществующее требование
    проходил гейт.

    Проверка условна по формату матрицы (тот же приём, что у lifecycle и
    `_check_task_traceability`): нет колонки задачи — требований к плану нет.
    Правила плана живут в `itsf_taskhub.plan_problems`, чтобы экспортёр и гейт
    не разъезжались.

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        trac_text: Текст `traceability-matrix.md`.
        defined: Идентификаторы, определённые в артефактах, по семействам.
        problems: Список накопленных проблем (дополняется на месте).
    """

    rows = _rows(trac_text)
    header = _matrix_header(rows)
    if header is None:
        return
    task_at = _column_index(header, _TASK_HEADERS)
    if task_at is None:
        return

    plan_path = run_dir / "plan.json"
    if not plan_path.is_file():
        problems.append(
            "plan.json отсутствует: в traceability-matrix.md есть колонка задачи (T-*), "
            "а плана Project Manager нет"
        )
        return
    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        problems.append(f"plan.json: не читается ({error})")
        return

    known = defined["BR"] | defined["FR"] | defined["NFR"] | defined["UC"]
    for problem in plan_problems(data, known):
        problems.append(f"plan.json: {problem}")

    raw_tasks = data.get("tasks") if isinstance(data, dict) else None
    plan_ids = {
        str(entry.get("id")).strip()
        for entry in (raw_tasks if isinstance(raw_tasks, list) else [])
        if isinstance(entry, dict) and entry.get("id")
    }
    matrix_ids: set[str] = set()
    for cells in rows:
        if not cells or cells is header:
            continue
        if task_at < len(cells):
            matrix_ids.update(TASK_ID_RE.findall(cells[task_at]))
    for ref in sorted(matrix_ids - plan_ids):
        problems.append(f"{ref}: в traceability-matrix.md есть задача, которой нет в plan.json")


#: Статус закрытого вопроса: ответ получен, источник указан.
CLOSED_STATUS = "закрыт"
#: Статус открытого вопроса: ответа нет.
OPEN_STATUS = "открыт"
#: Статус допущения: вопрос снят временным предположением, а не ответом.
ASSUMPTION_STATUS = "допущение"
#: Маркер источника ответа заказчика.
CUSTOMER_ANSWER_MARKER = "ответ заказчика"
#: Регулярка идентификатора вопроса в таблице открытых вопросов.
QUESTION_ID_RE: re.Pattern[str] = re.compile(r"\bQ-\d+\b")

#: Этапы, на которых вопрос может быть снят (значения поля `stage` из
#: `prompts/orchestrator.md` без гейтов и служебного `done`).
#: Согласованность закреплена тестом `test_registry_stage_enum_matches_orchestrator`.
QUESTION_STAGES: frozenset[str] = frozenset(
    {
        "intake",
        "business",
        "design_sketch",
        "system",
        "architecture",
        "validation",
        "plan",
        "design_cjm",
    }
)

#: Значения, которыми нельзя закрыть вопрос: причина или источник не названы.
_EMPTY_VALUES = frozenset({"", "-", "—", "–", "нет", "н/д", "n/a", "na", "none"})

#: Заголовки колонок реестра → ключи строки (`_normalize_question_header`).
_QUESTION_COLUMNS: dict[str, str] = {
    "id": "id",
    "тема": "topic",
    "вопрос": "question",
    "почемублокирует": "why",
    "почемубылбыблокером": "why",
    "ктоотвечает": "owner",
    "статус": "status",
    "закрытнаэтапе": "stage",
    "источникответа": "source",
    "ответ(источник)": "source",
    "чтообновлено": "artifacts",
    "переоткрывает": "reopens",
}

#: Артефакты, в которых проверяются ссылки на вопросы и маркеры гипотез.
#: `validation-report.md`, `hallucination-log.md` и `run-report.md` исключены:
#: там `[HYPOTHESIS: Q-n]` — цитата находки, а не живая помета.
_QUESTION_ARTIFACTS: tuple[str, ...] = (
    "brief.md",
    "personas.md",
    "jtbd.md",
    "business-requirements.md",
    "functional-requirements.md",
    "nonfunctional-requirements.md",
    "use-cases.md",
    "spec.md",
    "cjm.md",
    "risk-register.md",
    "human-oversight-plan.md",
    "traceability-matrix.md",
)

#: Ссылка на артефакт в ячейке реестра.
_ARTIFACT_FILE_RE: re.Pattern[str] = re.compile(r"[A-Za-z0-9_.-]+\.(?:md|mmd|bpmn)")
#: Ссылка на раздел артефакта (`spec.md §9`).
_SECTION_REF_RE: re.Pattern[str] = re.compile(r"([A-Za-z0-9_.-]+\.md)\s*§\s*(\d+)")
#: Живая помета допущения в артефакте.
_HYPOTHESIS_MARKER_RE: re.Pattern[str] = re.compile(
    r"\[HYPOTHESIS:\s*(Q-\d+)\]", re.IGNORECASE
)
#: Ссылка на переоткрытый вопрос: `Q-n: причина`.
_REOPEN_RE: re.Pattern[str] = re.compile(r"^(Q-\d+)\s*[:—–-]\s*(.+)$")


def _normalize_question_header(cell: str) -> str:
    """Привести заголовок колонки реестра к сравнимому виду.

    Args:
        cell: Текст ячейки шапки таблицы.

    Returns:
        Заголовок без пробелов, звёздочек и backticks, в нижнем регистре.
    """
    return re.sub(r"[\s*`]+", "", cell.strip().lower())


def _is_empty(value: str) -> bool:
    """Проверить, что значение — пустышка, а не содержательный текст.

    Args:
        value: Текст ячейки.

    Returns:
        True, если ячейка пуста или заполнена заглушкой (`—`, `нет`, `н/д`).
    """
    return value.strip().strip("`").lower() in _EMPTY_VALUES


def _status_kind(value: str) -> str:
    """Определить статус вопроса по значению ячейки.

    Args:
        value: Значение колонки «Статус».

    Returns:
        `закрыт`, `допущение`, `открыт` или пустая строка, если статус неизвестен.
    """
    lowered = value.strip().lower()
    for kind in (CLOSED_STATUS, ASSUMPTION_STATUS, OPEN_STATUS):
        if lowered.startswith(kind):
            return kind
    return ""


def _question_tables(text: str) -> list[tuple[dict[str, int], list[dict[str, str]]]]:
    """Разобрать таблицы вопросов по именам колонок.

    Позиционный разбор («первая и последняя ячейки») ломался, как только
    после «Статуса» появлялась новая колонка. Здесь колонка ищется по шапке:
    старые прогоны (`ID | Вопрос | Ответ (источник) | Статус`) и новые
    (`ID | Тема | ... | Переоткрывает`) разбираются одинаково.

    Args:
        text: Текст файла `open-questions.md`.

    Returns:
        Список пар «карта колонок» и «строки таблицы».
    """
    tables: list[tuple[dict[str, int], list[dict[str, str]]]] = []
    header: dict[str, int] | None = None
    rows: list[dict[str, str]] = []

    for line in text.splitlines():
        if not line.strip().startswith("|"):
            if header is not None:
                tables.append((header, rows))
            header, rows = None, []
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        normalized = [_normalize_question_header(cell) for cell in cells]
        if "id" in normalized and "статус" in normalized:
            if header is not None:
                tables.append((header, rows))
            header = {}
            for index, cell in enumerate(normalized):
                key = _QUESTION_COLUMNS.get(cell)
                if key is not None and key not in header:
                    header[key] = index
            rows = []
            continue
        if header is None:
            continue
        match = QUESTION_ID_RE.search(cells[0])
        if match is None:
            continue
        row = {"id": match.group(0), "_raw": " | ".join(cells)}
        for key, index in header.items():
            row[key] = cells[index] if index < len(cells) else ""
        rows.append(row)

    if header is not None:
        tables.append((header, rows))
    return tables


def _artifact_exists(run_dir: Path, name: str) -> bool:
    """Проверить, что артефакт прогона существует.

    Args:
        run_dir: Каталог прогона.
        name: Имя файла из ячейки реестра.

    Returns:
        True, если файл есть в прогоне или в `diagrams/`.
    """
    return (run_dir / name).is_file() or (run_dir / "diagrams" / name).is_file()


def _check_question_artifacts(
    question_id: str, cell: str, run_dir: Path, problems: list[str]
) -> None:
    """Проверить колонку «Что обновлено».

    Ответ, не дошедший до артефакта, — это закрытый на бумаге вопрос: именно
    так в chat-002 ответ про контур остался допущением в другой строке.

    Args:
        question_id: Идентификатор вопроса.
        cell: Значение колонки.
        run_dir: Каталог прогона.
        problems: Список проблем (дополняется на месте).
    """
    if _is_empty(cell):
        problems.append(
            f"{question_id}: не указано, что обновлено, — ответ не дошёл до артефактов"
        )
        return
    files = _ARTIFACT_FILE_RE.findall(cell)
    if not files:
        problems.append(f"{question_id}: в «Что обновлено» не назван ни один файл артефакта")
        return
    for name in files:
        if not _artifact_exists(run_dir, name):
            problems.append(
                f"{question_id}: артефакт {name} из «Что обновлено» не найден в прогоне"
            )


def _check_question_source(
    question_id: str, source: str, run_dir: Path, problems: list[str]
) -> None:
    """Проверить, что источник ответа существует, если он назван файлом.

    Args:
        question_id: Идентификатор вопроса.
        source: Значение колонки «Источник ответа».
        run_dir: Каталог прогона.
        problems: Список проблем (дополняется на месте).
    """
    for name in _ARTIFACT_FILE_RE.findall(source):
        if not _artifact_exists(run_dir, name):
            problems.append(f"{question_id}: источник ответа {name} не найден в прогоне")
    for name, number in _SECTION_REF_RE.findall(source):
        path = run_dir / name
        if path.is_file() and _section(path.read_text(encoding="utf-8"), number) is None:
            problems.append(f"{question_id}: источника {name} §{number} нет в прогоне")


def _check_legacy_row(row: dict[str, str], problems: list[str]) -> None:
    """Проверить строку старого формата (без темы и этапа).

    Args:
        row: Разобранная строка таблицы.
        problems: Список проблем (дополняется на месте).
    """
    question_id = row["id"]
    status = row.get("status", "").strip().lower()
    has_source = CUSTOMER_ANSWER_MARKER in row.get("_raw", "").lower()
    if status == CLOSED_STATUS and not has_source:
        problems.append(
            f"{question_id}: статус «{CLOSED_STATUS}», но источник ответа "
            "не указан — непонятно, на чём основан ответ"
        )
    if status == OPEN_STATUS and has_source:
        problems.append(
            f"{question_id}: статус «{OPEN_STATUS}», но источник ответа "
            "указан — вопрос помечен открытым, хотя ответ есть"
        )


def _check_registry_row(row: dict[str, str], run_dir: Path, problems: list[str]) -> None:
    """Проверить строку реестра P3.

    Args:
        row: Разобранная строка таблицы.
        run_dir: Каталог прогона (для проверки артефактов и источников).
        problems: Список проблем (дополняется на месте).
    """
    question_id = row["id"]
    status_value = row.get("status", "").strip()
    status = _status_kind(status_value)
    if not status:
        problems.append(
            f"{question_id}: неизвестный статус «{status_value}» в реестре "
            f"(допустимо: {CLOSED_STATUS}, {ASSUMPTION_STATUS}, {OPEN_STATUS})"
        )
        return

    topic = row.get("topic", "").strip()
    if _is_empty(topic):
        problems.append(
            f"{question_id}: не указана тема — повтор вопроса между этапами не проверить"
        )

    stage = row.get("stage", "").strip().lower()
    source = row.get("source", "").strip()
    artifacts = row.get("artifacts", "").strip()

    if status == OPEN_STATUS:
        if not _is_empty(source):
            problems.append(
                f"{question_id}: статус «{OPEN_STATUS}», но источник ответа указан — "
                "вопрос помечен открытым, хотя ответ есть"
            )
        if not _is_empty(stage):
            problems.append(
                f"{question_id}: статус «{OPEN_STATUS}», но указан этап закрытия «{stage}»"
            )
        return

    if _is_empty(stage):
        problems.append(
            f"{question_id}: не указан этап, на котором вопрос снят (Закрыт на этапе)"
        )
    elif stage not in QUESTION_STAGES:
        allowed = ", ".join(sorted(QUESTION_STAGES))
        problems.append(
            f"{question_id}: недопустимый этап «{stage}» (допустимо: {allowed})"
        )

    _check_question_artifacts(question_id, artifacts, run_dir, problems)
    if status == CLOSED_STATUS:
        if _is_empty(source):
            problems.append(
                f"{question_id}: статус «{CLOSED_STATUS}», но источник ответа "
                "не указан — непонятно, на чём основан ответ"
            )
        else:
            _check_question_source(question_id, source, run_dir, problems)


def _check_registry_cross(rows: list[dict[str, str]], problems: list[str]) -> None:
    """Проверить связи между строками реестра.

    Правило: тема закрытого вопроса не возвращается как открытая или как
    допущение без ссылки `Переоткрывает: Q-n: причина`. Это и есть реестр
    между этапами — следующий этап видит, что уже отвечено.

    Args:
        rows: Все строки всех таблиц файла.
        problems: Список проблем (дополняется на месте).
    """
    by_id = {row["id"]: row for row in rows}
    closed_topics: dict[str, list[str]] = {}
    for row in rows:
        if not row.get("question", "").strip():
            continue
        if _status_kind(row.get("status", "")) != CLOSED_STATUS:
            continue
        topic = row.get("topic", "").strip().lower()
        if topic:
            closed_topics.setdefault(topic, []).append(row["id"])

    for row in rows:
        question_id = row["id"]
        if not row.get("question", "").strip():
            continue

        target = ""
        reopens = row.get("reopens", "").strip()
        if not _is_empty(reopens):
            match = _REOPEN_RE.match(reopens)
            if match is None:
                problems.append(
                    f"{question_id}: «Переоткрывает» в формате «Q-n: причина» "
                    f"(получено: {reopens!r})"
                )
            else:
                target, reason = match.group(1), match.group(2).strip()
                target_row = by_id.get(target)
                if target_row is None:
                    problems.append(
                        f"{question_id}: «Переоткрывает» ссылается на {target}, "
                        "которого нет в реестре"
                    )
                elif _status_kind(target_row.get("status", "")) != CLOSED_STATUS:
                    problems.append(
                        f"{question_id}: «Переоткрывает» ссылается на {target}, "
                        "но он не закрыт — переоткрывать нечего"
                    )
                if _is_empty(reason):
                    problems.append(f"{question_id}: переоткрытие без причины")

        if _status_kind(row.get("status", "")) == CLOSED_STATUS:
            continue
        topic = row.get("topic", "").strip().lower()
        if not topic:
            continue
        closed = closed_topics.get(topic, [])
        if not closed or (target and target in closed):
            continue
        problems.append(
            f"{question_id}: тема «{topic}» уже закрыта в {closed[0]} — повтор без "
            "«Переоткрывает: Q-n: причина»"
        )


def _check_question_references(
    rows: list[dict[str, str]],
    registry_rows: list[dict[str, str]],
    run_dir: Path,
    problems: list[str],
) -> None:
    """Проверить ссылки артефактов на реестр.

    Два дефекта: (1) вопрос закрыт, а артефакт всё ещё помечает его как
    гипотезу — ответ не перенесён; (2) артефакт ссылается на вопрос, которого
    в реестре нет, — строку удалили, трассировка порвалась.

    Args:
        rows: Все строки реестра.
        run_dir: Каталог прогона.
        problems: Список проблем (дополняется на месте).
    """
    known = {row["id"] for row in rows}
    # Маркеры проверяются только для закрытых вопросов реестра: старый формат
    # не знал этапа и мог держать пометку `[HYPOTHESIS: Q-n]` у закрытого
    # вопроса — его поведение не меняем.
    closed = {
        row["id"]
        for row in registry_rows
        if row.get("question", "").strip()
        and _status_kind(row.get("status", "")) == CLOSED_STATUS
    }
    for name in _QUESTION_ARTIFACTS:
        path = run_dir / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for question_id in _HYPOTHESIS_MARKER_RE.findall(text):
            question_id = question_id.upper()
            if question_id in closed:
                problems.append(
                    f"{name}: {question_id} закрыт, но артефакт всё ещё помечает его "
                    "как [HYPOTHESIS] — ответ не перенесён в требование"
                )
        for question_id in QUESTION_ID_RE.findall(text):
            question_id = question_id.upper()
            if question_id not in known:
                problems.append(
                    f"{name}: ссылка на {question_id}, которого нет в реестре "
                    "open-questions.md"
                )


def _check_open_questions(text: str, problems: list[str], run_dir: Path) -> None:
    """Проверить реестр вопросов и его связи с артефактами.

    Старый формат (без колонок «Тема» и «Закрыт на этапе») проверяется по
    прежним правилам: исторические прогоны не должны краснеть из-за контракта,
    которого в них не было. Новый формат проверяется полностью: тема, этап,
    источник, обновлённые артефакты, переоткрытие и живые пометы гипотез.

    Args:
        text: Текст файла `open-questions.md`.
        problems: Список накопленных проблем (дополняется на месте).
        run_dir: Каталог прогона (для проверки артефактов).
    """
    if not text.strip():
        return

    tables = _question_tables(text)
    rows = [row for _, table_rows in tables for row in table_rows]
    if not rows:
        return

    seen: set[str] = set()
    for row in rows:
        question_id = row["id"]
        if question_id in seen:
            problems.append(f"{question_id}: вопрос повторяется в open-questions.md")
        seen.add(question_id)

    registry_rows: list[dict[str, str]] = []
    for header, table_rows in tables:
        is_registry = "topic" in header and "stage" in header
        for row in table_rows:
            # Пустая шаблонная строка — не вопрос: шаблон не обязан быть заполнен.
            if not row.get("question", "").strip():
                continue
            if is_registry:
                registry_rows.append(row)
                _check_registry_row(row, run_dir, problems)
            else:
                _check_legacy_row(row, problems)

    if registry_rows:
        _check_registry_cross(rows, problems)
        _check_question_references(rows, registry_rows, run_dir, problems)


def _section(text: str, number: str) -> str | None:
    """Извлечь раздел markdown по его номеру заголовка.

    Args:
        text: Текст документа.
        number: Номер раздела (например, `6`).

    Returns:
        Содержимое раздела или ``None``, если раздела нет.
    """
    pattern = re.compile(
        rf"^##\s+{re.escape(number)}\.\s.*?$(.*?)(?=^##\s|\Z)",
        re.DOTALL | re.MULTILINE,
    )
    match = pattern.search(text)
    return match.group(1) if match else None


def _check_pdn_section(fr_text: str, spec_text: str, problems: list[str]) -> None:
    """Если требование затрагивает ПДн, раздел spec.md §6 должен быть заполнен.

    Персональные данные без раздела «Данные и безопасность» — это
    требование, о котором нельзя сказать, где оно лежит и когда
    удаляется. Проверка условна: если раздела нет вовсе, проблема тоже
    фиксируется (значит, его не заполнили).

    Args:
        fr_text: Текст `functional-requirements.md`.
        spec_text: Текст `spec.md`.
        problems: Список накопленных проблем (дополняется на месте).
    """
    touched: list[str] = []
    for cells in _rows(fr_text):
        if not cells:
            continue
        match = re.match(r"FR-\d+", cells[0])
        if match is None:
            continue
        if any(marker in " | ".join(cells) for marker in PDN_MARKERS):
            touched.append(match.group(0))
    if not touched:
        return

    section = _section(spec_text, "6")
    if section is None:
        problems.append(
            f"{touched[0]}: затрагивает персональные данные, но раздел "
            "«Данные и безопасность» (spec.md §6) отсутствует"
        )
        return
    if any(marker in section for marker in EMPTY_SECTION_MARKERS):
        problems.append(
            f"{touched[0]}: затрагивает персональные данные, но spec.md §6 "
            "не заполнен (классификация, data residency, срок хранения)"
        )


def _check_nfr_measurability(text: str, problems: list[str]) -> bool:
    """Проверить NFR с мерой и методом, если колонки есть в шапке.

    Returns:
        True, если проверка применилась (колонка меры найдена).
    """

    rows = _rows(text)
    header = _find_header(rows)
    if header is None:
        return False
    measure_at = _column_index(header, _MEASURE_HEADERS)
    if measure_at is None:
        return False
    method_at = _column_index(header, _METHOD_HEADERS)

    for cells in rows:
        if not cells or cells is header:
            continue
        match = re.match(r"NFR-\d+", cells[0])
        if match is None:
            continue
        nfr = match.group(0)
        measure = cells[measure_at].strip() if measure_at < len(cells) else ""
        if not measure:
            problems.append(f"{nfr}: не указана мера/порог (колонка «Мера / Порог»)")
        if method_at is not None:
            method = cells[method_at].strip() if method_at < len(cells) else ""
            if not method:
                problems.append(f"{nfr}: не указан метод проверки")
    return True


def _check_negative_acceptance(text: str, problems: list[str]) -> None:
    """Проверить негативный AC и стоп-слова, если колонки есть в шапке."""

    rows = _rows(text)
    header = _find_header(rows)
    if header is None:
        return
    negative_at = _column_index(header, _NEGATIVE_AC_HEADERS)
    if negative_at is None:
        return
    bdd_at = _column_index(header, _BDD_HEADERS)

    for cells in rows:
        if not cells or cells is header:
            continue
        match = re.match(r"FR-\d+", cells[0])
        if match is None:
            continue
        fr = match.group(0)
        negative = cells[negative_at] if negative_at < len(cells) else ""
        if AC_RE.search(negative) is None:
            problems.append(f"{fr}: нет негативного критерия приёмки (AC-*)")
        for index in (bdd_at, negative_at):
            if index is None or index >= len(cells):
                continue
            lowered = cells[index].lower()
            for word in VAGUE_WORDS:
                if word in lowered:
                    problems.append(f"{fr}: критерий приёмки содержит стоп-слово «{word}»")


def _alternative_count(cell: str) -> int:
    """Посчитать альтернативы в ячейке ADR."""

    parts = re.split(r"<br\s*/?>|\n|;", cell)
    return len([part for part in parts if part.strip()])


def _check_adr(spec_text: str, problems: list[str]) -> None:
    """Проверить ADR с статусом, альтернативами и последствиями (условно)."""

    section = _section(spec_text, "10")
    if section is None:
        return
    rows = _rows(section)
    header = _find_header(rows)
    if header is None:
        return
    status_at = _column_index(header, _ADR_STATUS_HEADERS)
    if status_at is None:
        return
    alternatives_at = _column_index(header, _ADR_ALT_HEADERS)
    if alternatives_at is None:
        problems.append("spec.md §10: нет колонки «Рассмотренные альтернативы»")
        return
    consequences_at = _column_index(header, _ADR_CONS_HEADERS)

    for cells in rows:
        if not cells or cells is header:
            continue
        match = re.match(r"ADR-\d+", cells[0])
        if match is None:
            continue
        adr = match.group(0)
        status = cells[status_at].strip() if status_at < len(cells) else ""
        if status.lower() not in VALID_ADR_STATUSES:
            allowed = ", ".join(sorted(VALID_ADR_STATUSES))
            problems.append(
                f"{adr}: недопустимый статус ADR «{status}» (допустимо: {allowed})"
            )
        alternatives = cells[alternatives_at] if alternatives_at < len(cells) else ""
        if _alternative_count(alternatives) < 2:
            problems.append(f"{adr}: меньше двух рассмотренных альтернатив")
        consequences = cells[consequences_at] if consequences_at is not None and consequences_at < len(cells) else ""
        if not consequences.strip():
            problems.append(f"{adr}: не указаны последствия решения")


def _check_gate_reports(text: str, problems: list[str]) -> None:
    """Проверить ответы гейтов из раздела «Гейты» в validation-report.md.

    Проверка условна, как lifecycle-колонки: старые прогоны раздела не имеют
    и принимаются. Если раздел есть, вердикт гейта обязан быть машинно-читаемым
    (`checks[]`): гейт-печать «passed при незакрытых пунктах» — дефект волны C,
    и он ловится здесь, а не глазами.

    Args:
        text: Содержимое `validation-report.md`.
        problems: Список проблем, куда дописываются находки.
    """
    payloads, parse_problems = extract_gate_payloads(text)
    problems.extend(f"validation-report.md: {problem}" for problem in parse_problems)
    for payload in payloads:
        for problem in validate_gate_payload(payload):
            problems.append(f"validation-report.md: {problem}")


def _contract_producers(root: Path) -> dict[str, str]:
    """Прочитать из контракта объявление «кто пишет артефакт».

    Args:
        root: Корень репозитория.

    Returns:
        Отображение «имя файла артефакта → producer». Пусто, если контракт
        недоступен: проверка не имеет права падать на отсутствии
        необязательного источника.
    """

    path = root / CONTRACT_PATH
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    if not isinstance(data, dict):
        return {}
    result: dict[str, str] = {}
    for artifact in data.get("artifacts") or []:
        if not isinstance(artifact, dict):
            continue
        name = str(artifact.get("file") or "")
        if name:
            result[name] = str(artifact.get("producer") or "")
    return result


def _check_raci(text: str, problems: list[str]) -> None:
    """Проверить RACI-матрицу: ровно один утверждающий (`A`) на deliverable.

    Два `A` в строке — значит, за результат не отвечает никто; пустой `A` —
    решение без владельца. Проверка условная: нет файла или нет новой
    шапки — старый прогон принимается.

    Args:
        text: Текст `raci-matrix.md`.
        problems: Список проблем (дополняется на месте).
    """

    if not text.strip():
        return
    rows = _rows(text)
    header_index = -1
    a_index = -1
    for index, row in enumerate(rows):
        norm = [cell.strip().lower() for cell in row]
        if "deliverable" in norm and "a" in norm:
            header_index = index
            a_index = norm.index("a")
            break
    if header_index < 0:
        return
    for row in rows[header_index + 1 :]:
        if len(row) <= a_index:
            continue
        cells = [cell.strip() for cell in row]
        if all(set(cell) <= set("-: ") for cell in cells if cell):
            continue  # разделитель шапки
        if all(cell in {"", "...", "…"} for cell in cells):
            continue  # пустая строка-заглушка
        deliverable = cells[0] or "(без имени)"
        approvers = [part for part in re.split(r"[,;/]", cells[a_index]) if part.strip()]
        if len(approvers) != 1:
            problems.append(
                f"raci-matrix.md: у «{deliverable}» {len(approvers)} утверждающих "
                "(A) — нужен ровно один"
            )


def _check_kanban(run_dir: Path, problems: list[str]) -> None:
    """Проверить Kanban-доску: карточки совпадают с задачами плана.

    Доска производная от `plan.json`; расхождение означает, что доску
    правили руками или план изменился без пересборки. Проверка условная:
    нет доски или нет плана — старый прогон принимается.

    Args:
        run_dir: Каталог прогона.
        problems: Список проблем (дополняется на месте).
    """

    board_text = _read(run_dir / "kanban-board.md")
    if not board_text.strip():
        return
    plan_path = run_dir / "plan.json"
    if not plan_path.is_file():
        return
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    raw_tasks = plan.get("tasks") if isinstance(plan, dict) else None
    if not isinstance(raw_tasks, list):
        return
    plan_ids = {
        str(task.get("id"))
        for task in raw_tasks
        if isinstance(task, dict) and task.get("id")
    }
    board_ids = set(re.findall(r"\bT-\d+\b", board_text))
    missing = sorted(plan_ids - board_ids)
    extra = sorted(board_ids - plan_ids)
    if missing:
        problems.append(
            "kanban-board.md: задач из плана нет на доске: " + ", ".join(missing)
        )
    if extra:
        problems.append(
            "kanban-board.md: на доске задачи, которых нет в плане: " + ", ".join(extra)
        )


def template_artifacts_left_unfilled(
    run_dir: Path,
    templates_dir: Path,
    root: Path | None = None,
) -> list[str]:
    """Найти артефакты сборщика, оставшиеся шаблонными.

    Зачем. Сборщик обещан заполнить файл из ответа роли — но не заполнил:
    файл побайтово совпадает с шаблоном. Раньше это было не видно: прогон
    выглядел собранным, хотя часть файлов оставалась пустой (F050–F053).
    Граница объявлена в контракте полем `producer` (D030): артефакты агента и
    субагента наполняет человек, их шаблонность — не дефект.

    Args:
        run_dir: Каталог прогона.
        templates_dir: Каталог шаблонов.
        root: Корень репозитория (для чтения контракта). По умолчанию —
            корень пакета: контракт лежит рядом со `scripts/`, а не в
            каталоге прогона.

    Returns:
        Список проблем (пустой, если все артефакты сборщика заполнены).
    """

    if root is None:
        root = _REPO_ROOT_PATH
    problems: list[str] = []
    producers = _contract_producers(root)
    if not producers:
        return problems
    for name, producer in sorted(producers.items()):
        if producer != "collector":
            continue
        artifact = run_dir / name
        if not artifact.is_file():
            continue
        template = templates_dir / name
        if not template.is_file():
            continue
        if artifact.read_text(encoding="utf-8") == template.read_text(encoding="utf-8"):
            problems.append(
                f"{name}: остался шаблоном — сборщик объявлен его писателем, "
                "но файл не заполнен"
            )
    return problems


# --- E2E-GATES-0.3: машинные пункты гейта --------------------------------
#
# 17 из 35 пунктов проверяет код, а не модель (`prompts/gate-checklists.yaml`,
# `machine: true`). Правила не дублируют существующие `_check_*` (границы задачи
# E2E-GATES-0.3): те же функции вызываются повторно и дают вердикт по id,
# поэтому проверка остаётся одна. Вердикты вычисляются всегда; в проблемы
# `check_run` они попадают только если прогон заявляет вердикт гейта (раздел
# «Гейты» в `validation-report.md`) — иначе прогон без гейта краснел бы за
# пробел, который ловит сам гейт. Слияние вердиктов в чек-лист — задача 0.5.

#: Машинные пункты гейта (источник — `prompts/gate-checklists.yaml`).
MACHINE_ITEMS: tuple[str, ...] = (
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
)
#: Машинные пункты, для которых `na` — легальный вердикт (условные по входу).
MACHINE_NA_ALLOWED: frozenset[str] = frozenset({"SA-07", "SP-08"})
#: Статусы машинного пункта.
MACHINE_PASS = "pass"
MACHINE_FAIL = "fail"
MACHINE_NA = "na"

#: Ячейки-заглушки шаблонов: заполненными не считаются.
_PLACEHOLDER_CELLS: frozenset[str] = frozenset(
    {
        "low/med/high",
        "low/medium/high",
        "low/med",
        "med/high",
        "низкий/средний/высокий",
        "...",
        "…",
        "tbd",
        "todo",
        "заполнить",
    }
)
#: Явная запись «открытых вопросов нет» закрывает BA-09 без строк таблицы.
_NO_QUESTIONS_RE: re.Pattern[str] = re.compile(
    r"(открытых\s+вопросов\s+нет|нет\s+открытых\s+вопросов|вопросов\s+нет)", re.I
)
#: Следы субагентов в validation-report.md: отдельных файлов не бывает.
_FACT_CHECK_RE: re.Pattern[str] = re.compile(
    r"(fact[\s-]?check|факт[\s-]?чек|^##\s+Находки)", re.I | re.M
)
#: Маркеры threat model / STRIDE для требования с высоким риском.
_THREAT_RE: re.Pattern[str] = re.compile(
    r"("
    r"STRIDE|spoofing|tampering|repudiation|information\s+disclosure|"
    r"denial\s+of\s+service|elevation\s+of\s+privilege|"
    r"модель\s+угроз|threat\s+model|угроз"
    r")",
    re.I,
)
#: Заголовки колонки, которая действительно требует BDD (Given/When/Then).
#: Легаси-колонка «Критерий приёмки» без `(BDD)` содержит только id `AC-*`.
_BDD_STRICT_HEADERS: frozenset[str] = frozenset(
    {"критерийприёмки(bdd)", "acceptancecriteria(bdd)"}
)
#: Явная запись «противоречий не найдено» закрывает SP-06 без содержательной строки.
_NO_CONTRADICTION_RE: re.Pattern[str] = re.compile(
    r"(противоречи\w*\s+не\s+найден\w*|расхождени\w*\s+не\s+(найден|обнаружен)\w*|"
    r"нет\s+противоречий)",
    re.I,
)


def _capture(fn: Callable[..., None], *args: object) -> list[str]:
    """Вызвать проверку `_check_*` и вернуть её проблемы отдельным списком.

    Args:
        fn: Функция проверки, у которой `problems` — последний позиционный
            аргумент.
        *args: Аргументы до `problems`.

    Returns:
        Список проблем, порождённых проверкой (общий список не затрагивается).
    """
    problems: list[str] = []
    fn(*args, problems)
    return problems


def _is_separator_row(cells: list[str]) -> bool:
    """Строка-разделитель markdown-таблицы (`|---|:--:|`).

    Args:
        cells: Ячейки строки.

    Returns:
        True, если все непустые ячейки состоят только из `-`, `:` и пробелов.
    """
    non_empty = [cell for cell in cells if cell]
    if not non_empty:
        return False
    return all(set(cell) <= set("-: ") for cell in non_empty)


def _is_placeholder(cell: str) -> bool:
    """Ячейка пуста или содержит заглушку шаблона.

    Args:
        cell: Ячейка таблицы.

    Returns:
        True, если значение пустое или совпадает с заглушкой (`low/med/high`, `...`).
    """
    value = cell.strip().strip("`").strip()
    if _is_empty(value):
        return True
    return value.lower() in _PLACEHOLDER_CELLS


def _content_rows(text: str) -> list[list[str]]:
    """Строки данных markdown-таблиц без шапки и разделителей.

    Args:
        text: Текст артефакта.

    Returns:
        Список строк данных.
    """
    rows = _rows(text)
    content: list[list[str]] = []
    for index, cells in enumerate(rows):
        if not cells or _is_separator_row(cells):
            continue
        nxt = rows[index + 1] if index + 1 < len(rows) else None
        if nxt is not None and _is_separator_row(nxt):
            continue  # это шапка: за ней сразу идёт разделитель
        content.append(cells)
    return content


def _has_data(text: str, min_cells: int = 1) -> bool:
    """Есть ли в таблицах содержательная строка данных.

    Args:
        text: Текст артефакта.
        min_cells: Сколько содержательных ячеек нужно в строке.

    Returns:
        True, если найдена хотя бы одна строка с нужным числом значений.
    """
    for cells in _content_rows(text):
        strong = [cell for cell in cells if not _is_placeholder(cell)]
        if len(strong) >= min_cells:
            return True
    return False


def _filled_id_rows(text: str, id_re: re.Pattern[str]) -> int:
    """Число строк с id и хотя бы одной содержательной (не-id) ячейкой.

    Шаблонная строка (`| R-1 | | low/med/high | ... |`) заполненной не считается.

    Args:
        text: Текст артефакта.
        id_re: Регулярка id в первой колонке.

    Returns:
        Число заполненных строк.
    """
    count = 0
    for cells in _content_rows(text):
        if not cells or id_re.match(cells[0]) is None:
            continue
        if any(not _is_placeholder(cell) for cell in cells[1:]):
            count += 1
    return count


def _named_section(text: str, title: str) -> str:
    """Извлечь markdown-раздел `## <title>`.

    Args:
        text: Текст документа.
        title: Заголовок раздела без `##`.

    Returns:
        Содержимое раздела или пустая строка, если раздела нет.
    """
    pattern = re.compile(rf"(?ms)^##\s+{re.escape(title)}[^\n]*$(.*?)(?=^##\s|\Z)")
    match = pattern.search(text)
    return match.group(1) if match else ""


def _high_risk_frs(run_dir: Path) -> list[str]:
    """Требования `FR-*` с риском `high` (колонка «Риск» functional-requirements.md).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Идентификаторы требований с высоким риском.
    """
    rows = _rows(_read(run_dir / "functional-requirements.md"))
    header = _find_header(rows)
    if header is None:
        return []
    risk_at = _column_index(header, _RISK_HEADERS)
    if risk_at is None:
        return []
    high: list[str] = []
    for cells in rows:
        if not cells or cells is header:
            continue
        if re.match(r"FR-\d+", cells[0]) is None:
            continue
        risk = cells[risk_at].strip().lower() if risk_at < len(cells) else ""
        if risk == "high":
            high.append(cells[0])
    return high


def _has_threat_model(run_dir: Path) -> bool:
    """Есть ли в spec.md модель угроз (STRIDE или её маркеры).

    Args:
        run_dir: Каталог прогона.

    Returns:
        True, если threat model найден.
    """
    return bool(_THREAT_RE.search(_read(run_dir / "spec.md")))


def _verdict(problems: list[str]) -> tuple[str, str]:
    """Свести список проблем проверки к вердикту `pass`/`fail`.

    Args:
        problems: Проблемы, порождённые правилом.

    Returns:
        Пару (status, reason).
    """
    if problems:
        return MACHINE_FAIL, "; ".join(problems[:3])
    return MACHINE_PASS, ""


def _machine_ba04(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """BA-04: JTBD сформулированы и связаны с персонами (J→P).

    «Сформулированы» — jtbd.md не пуст; «связаны» — проверка J→P
    (`_check_j_persons`). Формат без `J-*` (напр. `JTBD-*`) машина не разбирает:
    проверка J→P становится no-op, как и у одноимённой существующей проверки.
    """
    jtbd_text = _read(run_dir / "jtbd.md")
    if not jtbd_text.strip():
        return MACHINE_FAIL, "jtbd.md: файл пуст — JTBD не сформулированы"
    return _verdict(_capture(_check_j_persons, jtbd_text, defined["P"]))


def _machine_ba09(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """BA-09: открытые вопросы выписаны (open-questions.md)."""
    del defined
    text = _read(run_dir / "open-questions.md")
    if _filled_id_rows(text, QUESTION_ID_RE) >= 1 or _NO_QUESTIONS_RE.search(text):
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "open-questions.md: открытые вопросы не выписаны"


#: Признак строки с метрикой успеха в `brief.md §Цель` (новый формат сборщика).
_METRIC_HINT_RE: re.Pattern[str] = re.compile(r"метрик[аи]\s+успеха", re.I)
#: Числовая цель метрики: в очищенном §Цель должно быть число (80%, 6 месяцев).
_METRIC_TARGET_RE: re.Pattern[str] = re.compile(r"\d")
#: Маркеры-гипотезы и id вопросов: их цифры не считаются числовой целью.
_METRIC_NOISE_RE: re.Pattern[str] = re.compile(r"\[[^\]]*\]|\bQ-\d+\b", re.I)
#: Заголовок колонки связи JTBD с метрикой успеха (в нормализованном виде).
_JTBD_METRIC_HEADER_HINTS: tuple[str, ...] = (
    "метрикойуспеха",
    "successmetric",
    "success_metric",
)


def _machine_ba02(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """BA-02: success metric измерим (числовая цель в `brief.md §Цель`).

    Новый формат сборщика пишет строку «**Метрика успеха:** …; цель: N%…».
    Метрика без числовой цели — провал. Легаси-бриф без маркера «метрика
    успеха» принимается: старый формат не знал этой строки (условная
    проверка по формату, как SA-06/SA-09).
    """
    del defined
    brief = _read(run_dir / "brief.md")
    if not brief.strip():
        return MACHINE_FAIL, "brief.md: файл пуст — метрику успеха не проверить"
    goal = _named_section(brief, "Цель") or brief
    if not _METRIC_HINT_RE.search(goal):
        return MACHINE_PASS, ""
    clean = _METRIC_NOISE_RE.sub(" ", goal)
    if _METRIC_TARGET_RE.search(clean):
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "brief.md: метрика успеха без числовой цели"


def _machine_ba05(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """BA-05: JTBD связаны с success metric PM (колонка метрики заполнена).

    Новый формат `jtbd.md` несёт колонку «Связь с метрикой успеха» — у каждой
    строки `J-*` она заполнена. Легаси-`jtbd.md` без такой колонки принимается
    (условная проверка по формату, как SA-06/SA-09).
    """
    del defined
    text = _read(run_dir / "jtbd.md")
    if not text.strip():
        return MACHINE_FAIL, "jtbd.md: файл пуст — JTBD не сформулированы"
    rows = _rows(text)
    header = _find_header(rows)
    if header is None:
        # Легаси-формат без таблицы (`JTBD-1: …` списком) — проверять нечего.
        return MACHINE_PASS, ""
    metric_at: int | None = None
    for index, cell in enumerate(header):
        normalized = _normalize_header(cell)
        if any(hint in normalized for hint in _JTBD_METRIC_HEADER_HINTS):
            metric_at = index
            break
    if metric_at is None:
        return MACHINE_PASS, ""
    seen = 0
    empty: list[str] = []
    for cells in rows:
        if not cells or cells is header:
            continue
        if re.match(r"J-\d+", cells[0]) is None:
            continue
        seen += 1
        value = cells[metric_at].strip() if metric_at < len(cells) else ""
        if _is_placeholder(value):
            empty.append(cells[0])
    if seen == 0:
        return MACHINE_FAIL, "jtbd.md: нет строк JTBD"
    if empty:
        return MACHINE_FAIL, "jtbd.md: нет связи с метрикой успеха у " + ", ".join(empty[:5])
    return MACHINE_PASS, ""


def _uc_filled(text: str) -> bool:
    """Есть ли в `use-cases.md` заполненный use case (таблица или раздел UC-*).

    Args:
        text: Текст `use-cases.md`.

    Returns:
        True, если найден `UC-*` с содержанием (не шаблонная строка).
    """

    if _filled_id_rows(text, ID_PATTERNS["UC"]) >= 1:
        return True
    for line in text.splitlines():
        match = re.search(r"\bUC-\d+\b", line)
        if match is None:
            continue
        rest = line[match.end() :]
        if re.sub(r"[\s|`*:—\-–#.]+", "", rest):
            return True
    return False


def _machine_sa01(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SA-01: use cases описаны (есть заполненный `UC-*` в use-cases.md).

    Легаси-совместимо: принимает и таблицу, и разделы `## UC-1: …`; шаблонная
    строка `| UC-1 |  |  |` заполненной не считается.
    """
    del defined
    text = _read(run_dir / "use-cases.md")
    if not text.strip():
        return MACHINE_FAIL, "use-cases.md: файл пуст — use cases не описаны"
    if _uc_filled(text):
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "use-cases.md: нет заполненных UC-*"


def _machine_sa02(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SA-02: функциональные требования перечислены (есть FR-*)."""
    del run_dir
    if defined["FR"]:
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "functional-requirements.md: нет ни одного FR-*"


def _machine_sa06(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SA-06: у каждого FR критерий приёмки в формате BDD (условно по колонке)."""
    del defined
    rows = _rows(_read(run_dir / "functional-requirements.md"))
    header = _find_header(rows)
    if header is None:
        return MACHINE_PASS, ""  # таблицы FR нет — проверка условна
    bdd_at = _column_index(header, _BDD_STRICT_HEADERS)
    if bdd_at is None:
        return MACHINE_PASS, ""  # нет BDD-колонки — легаси-формат принимается
    bad: list[str] = []
    for cells in rows:
        if not cells or cells is header:
            continue
        if re.match(r"FR-\d+", cells[0]) is None:
            continue
        cell = cells[bdd_at] if bdd_at < len(cells) else ""
        missing = [marker for marker in BDD_MARKERS if marker not in cell]
        if AC_RE.search(cell) is None or missing:
            bad.append(cells[0])
    if bad:
        return MACHINE_FAIL, "не BDD-критерий у " + ", ".join(bad[:5])
    return MACHINE_PASS, ""


def _machine_threat(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SA-07/SP-08: требование с риском high имеет threat model (иначе na)."""
    del defined
    high = _high_risk_frs(run_dir)
    if not high:
        return MACHINE_NA, ""
    if _has_threat_model(run_dir):
        return MACHINE_PASS, ""
    return MACHINE_FAIL, (
        "высокий риск у " + ", ".join(high[:5]) + ", но в spec.md нет threat model (STRIDE)"
    )


def _machine_sa09(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SA-09: у каждого NFR есть мера/порог и метод проверки (условно)."""
    del defined
    problems: list[str] = []
    applied = _check_nfr_measurability(
        _read(run_dir / "nonfunctional-requirements.md"), problems
    )
    if not applied:
        spec_nfr = _section(_read(run_dir / "spec.md"), "4")
        if spec_nfr is not None:
            _check_nfr_measurability(spec_nfr, problems)
    return _verdict(problems)


def _machine_sa10(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SA-10: у каждого FR есть негативный критерий приёмки (условно)."""
    del defined
    return _verdict(
        _capture(_check_negative_acceptance, _read(run_dir / "functional-requirements.md"))
    )


def _machine_sp02(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SP-02: связь BR→FR намечена в traceability-matrix.md."""
    problems = _capture(
        _check_br_coverage,
        _read(run_dir / "functional-requirements.md"),
        _read(run_dir / "business-requirements.md"),
        _read(run_dir / "traceability-matrix.md"),
    )
    problems += _capture(
        _check_traceability, _read(run_dir / "traceability-matrix.md"), defined
    )
    return _verdict(problems)


def _machine_sp03(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SP-03: risk register заполнен (есть содержательные строки R-*)."""
    del defined
    text = _read(run_dir / "risk-register.md")
    if _filled_id_rows(text, ID_PATTERNS["R"]) >= 1:
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "risk-register.md: реестр рисков не заполнен"


def _machine_sp04(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SP-04: human oversight plan намечен (есть строки с этапами и ролями)."""
    del defined
    text = _read(run_dir / "human-oversight-plan.md")
    if _has_data(text, min_cells=2):
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "human-oversight-plan.md: план надзора не намечен"


def _machine_sp05(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SP-05: fact-check прогнан, hallucination-log.md заполнен."""
    del defined
    report = _read(run_dir / "validation-report.md")
    log = _read(run_dir / "hallucination-log.md")
    missing: list[str] = []
    if not _FACT_CHECK_RE.search(report):
        missing.append("в отчёте валидации нет следа fact-check")
    if not _has_data(log, min_cells=2):
        missing.append("hallucination-log.md не заполнен")
    if missing:
        return MACHINE_FAIL, "; ".join(missing)
    return MACHINE_PASS, ""


def _machine_sp06(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SP-06: requirements-critic прогнан, расхождения зафиксированы."""
    del defined
    report = _read(run_dir / "validation-report.md")
    contradictions = _named_section(report, "Противоречия")
    # Только раздел «Противоречия» (данные или явное «не найдено»). Раньше
    # здесь был ещё поиск слова «критик» по всему отчёту — он ловил сам себя:
    # записанный вердикт гейта содержит «расхождения критика…», и после
    # бэкфилла SP-06 «становился» пройденным (E2E-GATES-0.8).
    if _has_data(contradictions, min_cells=2) or _NO_CONTRADICTION_RE.search(contradictions):
        return MACHINE_PASS, ""
    return MACHINE_FAIL, "расхождения критика не зафиксированы в отчёте валидации"


def _machine_sp09(run_dir: Path, defined: dict[str, set[str]]) -> tuple[str, str]:
    """SP-09: ADR имеют статус, две альтернативы и последствия (условно)."""
    del defined
    return _verdict(_capture(_check_adr, _read(run_dir / "spec.md")))


#: Правило на каждый машинный пункт: id → функция (run_dir, defined) → вердикт.
MACHINE_RULES: dict[str, Callable[[Path, dict[str, set[str]]], tuple[str, str]]] = {
    "BA-02": _machine_ba02,
    "BA-04": _machine_ba04,
    "BA-05": _machine_ba05,
    "BA-09": _machine_ba09,
    "SA-01": _machine_sa01,
    "SA-02": _machine_sa02,
    "SA-06": _machine_sa06,
    "SA-07": _machine_threat,
    "SA-09": _machine_sa09,
    "SA-10": _machine_sa10,
    "SP-02": _machine_sp02,
    "SP-03": _machine_sp03,
    "SP-04": _machine_sp04,
    "SP-05": _machine_sp05,
    "SP-06": _machine_sp06,
    "SP-08": _machine_threat,
    "SP-09": _machine_sp09,
}


def machine_gate_verdicts(
    run_dir: Path,
    defined: dict[str, set[str]] | None = None,
) -> dict[str, tuple[str, str]]:
    """Вычислить вердикты по 14 машинным пунктам гейта.

    Args:
        run_dir: Каталог прогона.
        defined: Определения ID по семействам; если не передано — собираются
            из артефактов прогона.

    Returns:
        Отображение «id пункта → (status, reason)». `status` — `pass`, `fail`
        или `na` (только для `na_allowed` пунктов; иначе `na` превращается в
        `fail` — нарушение контракта).
    """
    if defined is None:
        defined = {
            family: _defined(_read(run_dir / filename), family)
            for family, filename in ARTIFACT_FILES.items()
        }
    verdicts: dict[str, tuple[str, str]] = {}
    for item_id in MACHINE_ITEMS:
        status, reason = MACHINE_RULES[item_id](run_dir, defined)
        if status == MACHINE_NA and item_id not in MACHINE_NA_ALLOWED:
            status, reason = MACHINE_FAIL, "вердикт na недопустим для этого пункта"
        verdicts[item_id] = (status, reason)
    return verdicts


def _machine_gate_problems(run_dir: Path, defined: dict[str, set[str]]) -> list[str]:
    """Расхождения записанного вердикта с кодом по машинным пунктам.

    Легитимный машинный провал — не проблема прогона: он записан в вердикте и
    отправляет на возврат. Проблема — расхождение: записано `pass`, а код говорит
    `fail` (гейт-печать/ложное прохождение) или записано `fail`, а код — `pass`
    (ложный провал). Гейт считается произведённым, если прогон заявляет вердикт
    (раздел «Гейты»); без раздела проверка не применяется. Слияние вердиктов —
    задача 0.5, здесь — сверка записанного с кодом.

    Args:
        run_dir: Каталог прогона.
        defined: Определения ID по семействам.

    Returns:
        Список расхождений по id машинного пункта.
    """
    payloads, _parse_problems = extract_gate_payloads(
        _read(run_dir / "validation-report.md")
    )
    if not payloads:
        return []
    machine = machine_gate_verdicts(run_dir, defined)
    problems: list[str] = []
    for payload in payloads:
        checks = payload.get("checks")
        if not isinstance(checks, list):
            continue
        for raw_check in checks:
            if not isinstance(raw_check, dict):
                continue
            item_id = str(raw_check.get("id") or "")
            if item_id not in machine:
                continue  # не машинный пункт — решает модель
            code_status, reason = machine[item_id]
            recorded = str(raw_check.get("status") or "")
            if recorded and recorded != code_status:
                detail = f" — {reason}" if reason else ""
                problems.append(
                    f"{item_id}: записано {recorded}, код {code_status}{detail} — расхождение"
                )
    return problems


def check_run(run_dir: Path) -> list[str]:
    """Проверить согласованность прогона.

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).

    Returns:
        Список проблем; пустой список означает, что прогон согласован.
    """
    if not run_dir.is_dir():
        return [f"нет каталога прогона: {run_dir}"]

    defined: dict[str, set[str]] = {}
    for family, filename in ARTIFACT_FILES.items():
        defined[family] = _defined(_read(run_dir / filename), family)

    problems: list[str] = []
    fr_text = _read(run_dir / "functional-requirements.md")
    br_text = _read(run_dir / "business-requirements.md")
    trac_text = _read(run_dir / "traceability-matrix.md")
    _check_fr_sources(fr_text, defined["BR"], problems)
    _check_fr_lifecycle(fr_text, problems)
    _check_fr_criteria(fr_text, problems)
    _check_j_persons(_read(run_dir / "jtbd.md"), defined["P"], problems)
    _check_uc_trace(
        _read(run_dir / "use-cases.md"),
        _read(run_dir / "jtbd.md"),
        defined["J"],
        problems,
    )
    _check_diagrams(run_dir / "diagrams", defined, problems)
    _check_br_coverage(fr_text, br_text, trac_text, problems)
    spec_text = _read(run_dir / "spec.md")
    _check_pdn_section(fr_text, spec_text, problems)
    applied = _check_nfr_measurability(
        _read(run_dir / "nonfunctional-requirements.md"), problems
    )
    if not applied:
        spec_nfr = _section(spec_text, "4")
        if spec_nfr is not None:
            _check_nfr_measurability(spec_nfr, problems)
    _check_negative_acceptance(fr_text, problems)
    _check_adr(spec_text, problems)
    _check_traceability(trac_text, defined, problems)
    _check_task_traceability(trac_text, defined["FR"], problems)
    _check_evidence(trac_text, problems)
    _check_test_id(trac_text, problems)
    _check_plan(run_dir, trac_text, defined, problems)
    _check_raci(_read(run_dir / "raci-matrix.md"), problems)
    _check_kanban(run_dir, problems)
    _check_open_questions(_read(run_dir / "open-questions.md"), problems, run_dir)
    _check_gate_reports(_read(run_dir / "validation-report.md"), problems)
    problems.extend(_machine_gate_problems(run_dir, defined))
    problems.extend(
        template_artifacts_left_unfilled(run_dir, _REPO_ROOT_PATH / TEMPLATES_DIR)
    )
    return problems


#: Отчёты, в которых должна быть шапка провенанса (PFA-2.1).
PROVENANCE_REPORTS: tuple[str, ...] = ("run-report.md", "validation-report.md")


def provenance_warnings(run_dir: Path) -> list[str]:
    """Предупреждения о шапке провенанса отчётов прогона (PFA-2.1).

    Новый прогон (`sources/` есть) обязан нести заполненную шапку
    провенанса в `run-report.md` и `validation-report.md`: иначе вердикт
    не воспроизвести. Старый прогон без `sources/` пропускается — его
    провенанс не восстановить. Это предупреждение (не проблема): код
    возврата `check_run` не меняется.

    Args:
        run_dir: Каталог прогона.

    Returns:
        Список предупреждений (пусто — всё в порядке или прогон старый).
    """
    if not (run_dir / "sources").is_dir():
        return []
    warnings: list[str] = []
    for name in PROVENANCE_REPORTS:
        text = _read(run_dir / name)
        if not text.strip():
            warnings.append(f"{name}: нет файла для шапки провенанса (PFA-2.1)")
            continue
        if not has_provenance_header(text):
            warnings.append(
                f"{name}: нет шапки провенанса (версия фреймворка, sha256 манифеста "
                "источников, sha256 промптов) — PFA-2.1"
            )
    return warnings


def main(argv: list[str]) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (путь к прогону).

    Returns:
        0 — проблем нет; 1 — найдены проблемы; 2 — неверные аргументы.
    """
    # `--json` — отдельная ветвь вывода: человеческие print-строки не меняются.
    json_mode = "--json" in argv
    positional = [arg for arg in argv[1:] if arg != "--json"]
    if not positional:
        print("Использование: check_run.py <output/run-id>")
        return 2
    run_dir = Path(positional[0])
    problems = check_run(run_dir)
    warnings = provenance_warnings(run_dir)
    if json_mode:
        emit(
            ok=not problems,
            problems=problems,
            details={"run_dir": str(run_dir), "warnings": warnings},
        )
        return 0 if not problems else 1
    if not problems:
        print(f"check-run: OK ({run_dir})")
        for warning in warnings:
            print(f"  ~ {warning}", file=sys.stderr)
        return 0
    print(f"check-run: FAILED ({run_dir}) — {len(problems)} проблем:")
    for problem in problems:
        print(f"  - {problem}")
    for warning in warnings:
        print(f"  ~ {warning}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

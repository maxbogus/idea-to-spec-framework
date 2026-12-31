"""Проверка папки источников прогона (PFA-0.3).

Зачем. Манифест без проверки — просто файл. Здесь структура источников
проверяется машиной, чтобы основание нельзя было «потерять» молча:

- `manifest.jsonl` — поля контракта, дубль `source_id` (последняя запись по id
  действует, но сам дубль — дефект), формат `sha256`/даты, словарь статусов;
- файл из `file` существует, `sha256` совпадает с байтами файла;
- внешний источник (`url` непустой или `kind: external`) не бывает
  «подтверждено»;
- каждое `S-NNN` в артефактах прогона есть в манифесте;
- файлы `raw/` без записи в манифесте — пропуск с причиной (предупреждение);
- источник со статусом «не прочитано» — пропуск с причиной (предупреждение).

Нет папки `sources/` — пропуск с сообщением (старые прогоны не ломаются).
Дословность цитат (`«…» (S-NNN#pN)`) проверяет код (PFA-0.4/1.4).
Пересмотр оснований по хешу — `review_run_sources` / `check_sources.py --review`
(PFA-2.2): сравнивает записанный `sha256` с текущим файлом.
Оглавление источников — `render_sources_index` / `make sources-index` (PFA-2.3):
таблица из манифеста и ссылок `S-*`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from idea_to_spec.quote_check import (
    QUOTED_CITATION_RE,
    check_quote,
    normalize_text,
    paragraph_anchor,
)
from idea_to_spec.source_manifest import (
    ALLOWED_STATUSES,
    MANIFEST_NAME,
    RAW_DIRNAME,
    SOURCE_ID_RE,
    sha256_bytes,
    sources_dir,
)

#: Обязательные поля записи манифеста (контракт `templates/sources-readme.md`).
REQUIRED_FIELDS: tuple[str, ...] = (
    "source_id",
    "file",
    "url",
    "retrieved",
    "kind",
    "license",
    "sha256",
    "status",
    "added_by",
)

_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REF_RE = re.compile(r"\bS-\d+\b")


@dataclass(frozen=True)
class SourcesCheckResult:
    """Итог проверки источников одного прогона.

    Attributes:
        run_dir: Проверенный прогон.
        skipped: `sources/` нет — проверять нечего (старый прогон).
        problems: Дефекты, роняющие гейт.
        warnings: Пропуски с причиной (файлы `raw/` без записи).
        sources: Число источников (эффективных записей манифеста).
        references: Сколько ссылок `S-NNN` найдено в артефактах.
        quotes_checked: Сколько цитат-ссылок `«…» (S-NNN#pN)` проверено.
        quotes_confirmed: Сколько из них подтверждено дословно.
    """

    run_dir: Path
    skipped: bool
    problems: list[str]
    warnings: list[str]
    sources: int
    references: int
    quotes_checked: int = 0
    quotes_confirmed: int = 0


@dataclass(frozen=True)
class SourceReview:
    """Итог пересмотра одного источника по хешу (PFA-2.2).

    Attributes:
        source_id: Идентификатор источника (`S-NNN`).
        file: Путь к файлу относительно `sources/` (или пусто).
        recorded: `sha256` из манифеста.
        actual: Текущий `sha256` файла (пусто, если файла нет).
        changed: Файл изменился после записи — основание устарело.
    """

    source_id: str
    file: str
    recorded: str
    actual: str
    changed: bool

    @property
    def status(self) -> str:
        """Человекочитаемый статус: «изменился» или «не изменился»."""
        return "изменился" if self.changed else "не изменился"


def _parse_manifest(manifest: Path) -> tuple[list[tuple[int, dict[str, Any]]], list[str]]:
    """Разобрать манифест построчно, собрав проблемы вместо исключения.

    Args:
        manifest: Путь к `manifest.jsonl`.

    Returns:
        Пары «номер строки, запись» и список проблем разбора.
    """
    entries: list[tuple[int, dict[str, Any]]] = []
    problems: list[str] = []
    for line_no, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"manifest.jsonl:{line_no}: невалидный JSON ({exc})")
            continue
        if not isinstance(parsed, dict):
            problems.append(f"manifest.jsonl:{line_no}: ожидался JSON-объект")
            continue
        entries.append((line_no, parsed))
    return entries, problems


def _effective_entries(
    entries: list[tuple[int, dict[str, Any]]],
    problems: list[str],
) -> dict[str, dict[str, Any]]:
    """Собрать эффективные записи: последняя по `source_id` действует.

    Args:
        entries: Разобранные записи с номерами строк.
        problems: Список проблем, куда добавляются дубли и неверный id.

    Returns:
        «source_id → запись» (последняя по файлу).
    """
    seen: dict[str, int] = {}
    effective: dict[str, dict[str, Any]] = {}
    for line_no, entry in entries:
        sid = str(entry.get("source_id") or "")
        if not sid:
            problems.append(f"manifest.jsonl:{line_no}: нет source_id")
            continue
        if not SOURCE_ID_RE.match(sid):
            problems.append(f"manifest.jsonl:{line_no}: source_id {sid!r} не в формате S-NNN")
            continue
        if sid in seen:
            problems.append(f"дубль source_id {sid} (строки {seen[sid]} и {line_no})")
        else:
            seen[sid] = line_no
        effective[sid] = entry  # последняя запись по id действует
    return effective


#: Виды источника, означающие внешний (наравне с непустым `url`).
_EXTERNAL_KINDS: frozenset[str] = frozenset({"external", "внешний"})


def _is_external(entry: dict[str, Any]) -> bool:
    """Внешний ли источник: непустой `url` или `kind` = external/внешний.

    Args:
        entry: Запись манифеста.

    Returns:
        True, если источник внешний и не может быть «подтверждено».
    """
    if str(entry.get("url") or "").strip():
        return True
    return str(entry.get("kind") or "").strip().lower() in _EXTERNAL_KINDS


def _check_entry(entry: dict[str, Any], sources: Path, problems: list[str]) -> None:
    """Проверить одну эффективную запись манифеста.

    Args:
        entry: Запись манифеста.
        sources: Каталог `sources/`.
        problems: Список проблем, куда добавляются дефекты.
    """
    sid = str(entry.get("source_id") or "?")
    for field in REQUIRED_FIELDS:
        if field not in entry:
            problems.append(f"{sid}: нет поля {field!r}")

    status = str(entry.get("status") or "")
    if status not in ALLOWED_STATUSES:
        problems.append(f"{sid}: недопустимый статус {status!r}")

    url = str(entry.get("url") or "").strip()
    if _is_external(entry) and status == "подтверждено":
        problems.append(
            f"{sid}: внешний источник (url или kind=external) не может быть «подтверждено»"
        )

    sha = str(entry.get("sha256") or "")
    if sha and not _HEX64_RE.match(sha):
        problems.append(f"{sid}: sha256 не 64 hex")

    retrieved = str(entry.get("retrieved") or "")
    if retrieved and not _DATE_RE.match(retrieved):
        problems.append(f"{sid}: retrieved {retrieved!r} не в формате ГГГГ-ММ-ДД")

    file_field = str(entry.get("file") or "")
    if not file_field and not url:
        problems.append(f"{sid}: нет ни file, ни url")
    if file_field:
        target = sources / file_field
        if not target.is_file():
            problems.append(f"{sid}: файл не найден: sources/{file_field}")
        elif sha:
            actual = sha256_bytes(target.read_bytes())
            if actual.lower() != sha.lower():
                problems.append(
                    f"{sid}: sha256 не совпадает (манифест {sha[:12]}…, файл {actual[:12]}…)"
                )


def _artifact_references(run_dir: Path, ids: set[str]) -> tuple[int, list[str]]:
    """Найти ссылки `S-NNN` в артефактах прогона и сверить с манифестом.

    Args:
        run_dir: Каталог прогона.
        ids: Идентификаторы из манифеста.

    Returns:
        Пары «всего вхождений ссылок» и «проблемы (ссылка вне манифеста)».
    """
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    total = 0
    for path in sorted(run_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for ref in _REF_RE.findall(text):
            total += 1
            if ref not in ids and (ref, path.name) not in seen:
                seen.add((ref, path.name))
                problems.append(f"ссылка {ref} вне манифеста ({path.name})")
    return total, problems


def _orphans(sources: Path, effective: dict[str, dict[str, Any]]) -> list[str]:
    """Файлы `raw/` без записи в манифесте — пропуск с причиной.

    Args:
        sources: Каталог `sources/`.
        effective: Эффективные записи манифеста.

    Returns:
        Список предупреждений.
    """
    raw_dir = sources / RAW_DIRNAME
    if not raw_dir.is_dir():
        return []
    referenced = {
        str(entry.get("file") or "").replace("\\", "/").strip() for entry in effective.values()
    }
    warnings: list[str] = []
    for path in sorted(raw_dir.iterdir()):
        if not path.is_file():
            continue
        rel = f"{RAW_DIRNAME}/{path.name}"
        if rel not in referenced:
            warnings.append(f"пропущен {rel}: нет записи в манифесте")
    return warnings

#: Отчёты и журналы не считаются «доменными артефактами»: там цитаты и вывод.
_NON_TASK_ARTIFACTS: frozenset[str] = frozenset(
    {"validation-report.md", "hallucination-log.md", "run-report.md"}
)

#: Слово доменного термина: кириллица/латиница, не короче 4 букв.
_TERM_RE = re.compile(r"[a-zа-яё]{4,}")

#: Цитаты в «ёлочках» и прямых кавычках — в термины задачи не входят.
_QUOTED_SPAN_RE = re.compile(r'«[^»]*»|"[^"]*"')

#: Служебные слова: не термины (иначе любая статья «совпадает»).
_STOPWORDS: frozenset[str] = frozenset(
    {
        "который", "которая", "которое", "которые", "которых", "которым",
        "будет", "будут", "может", "можно", "должен", "должна", "должно",
        "должны", "также", "только", "через", "после", "перед", "между",
        "чтобы", "потому", "поэтому", "когда", "если", "либо", "этого",
        "этом", "этой", "этих", "этот", "эта", "это", "эти", "всех",
        "всем", "есть", "быть", "было", "были", "был", "она", "они",
        "оно", "его", "ее", "её", "их", "нам", "нас", "вас", "вам",
        "себя", "свой", "свои", "своих", "вот", "уже", "ещё", "еще",
        "нет", "даже", "тоже", "того", "тому", "тех", "тем", "this",
        "that", "with", "from", "have", "has", "been", "will", "would",
        "should", "could", "their", "there", "where", "which", "while",
        "about", "into", "then", "them", "they", "your", "more", "most",
        "some", "such", "only", "also", "when", "what", "were", "are",
        "for", "and", "the", "not", "but", "all", "can", "its", "our",
        "out", "any", "use", "used", "using", "than",
    }
)


def _terms(text: str) -> set[str]:
    """Доменные термины текста: слова из ≥4 букв без служебных."""
    return {w for w in _TERM_RE.findall(text.casefold()) if w not in _STOPWORDS}


def _domain_terms(run_dir: Path) -> set[str]:
    """Доменные термины задачи из артефактов прогона (PFA-2.4).

    Цитаты в «ёлочках»/кавычках и отчёты не учитываются: иначе слова самой
    цитаты делали бы любой посторонний источник «релевантным».
    """
    terms: set[str] = set()
    for path in sorted(run_dir.glob("*.md")):
        if path.name in _NON_TASK_ARTIFACTS:
            continue
        text = _QUOTED_SPAN_RE.sub(" ", path.read_text(encoding="utf-8"))
        terms |= _terms(text)
    return terms


def _is_relevant(source_text: str, domain_terms: set[str]) -> bool:
    """Пересекаются ли термины источника с доменными терминами задачи."""
    if not domain_terms:
        return False
    return bool(_terms(source_text) & domain_terms)



def _quote_checks(
    run_dir: Path,
    sources: Path,
    effective: dict[str, dict[str, Any]],
) -> tuple[int, int, list[str]]:
    """Проверить дословность цитат-ссылок `«…» (S-NNN[#pN])` в артефактах.

    Ссылка вне манифеста и отсутствующий файл уже отмечены другими проверками,
    поэтому здесь такие цитаты пропускаются (без двойного сообщения).

    Args:
        run_dir: Каталог прогона.
        sources: Каталог `sources/`.
        effective: Эффективные записи манифеста.

    Returns:
        Тройка: проверено цитат, подтверждено дословно, проблемы.
    """
    problems: list[str] = []
    checked = 0
    confirmed = 0
    domain_terms = _domain_terms(run_dir)
    for path in sorted(run_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for match in QUOTED_CITATION_RE.finditer(text):
            quote = match.group("guillemet") or match.group("straight") or ""
            source_id = match.group("source")
            para = match.group("para")
            entry = effective.get(source_id)
            if entry is None:
                continue
            file_field = str(entry.get("file") or "")
            target = sources / file_field
            if not file_field or not target.is_file():
                continue
            try:
                full_text = target.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                problems.append(f"{source_id}: файл источника не читается как текст ({exc})")
                continue
            source_text = full_text
            anchor = source_id
            if para is not None:
                anchor = f"{source_id}#p{para}"
                anchored = paragraph_anchor(source_text, int(para))
                if anchored is None:
                    problems.append(f"{anchor}: абзац не найден в источнике ({path.name})")
                    continue
                source_text = anchored
            if not _is_relevant(full_text, domain_terms):
                problems.append(
                    f"{anchor}: источник не относится к задаче — нет общих доменных "
                    f"терминов ({path.name})"
                )
                continue
            checked += 1
            result = check_quote(quote, source_text)
            if result.confirmed:
                confirmed += 1
            else:
                snippet = normalize_text(quote)[:40]
                problems.append(
                    f"цитата «{snippet}…» ({anchor}): {result.reason} ({path.name})"
                )
    return checked, confirmed, problems


def _unread_warnings(effective: dict[str, dict[str, Any]]) -> list[str]:
    """Источники со статусом «не прочитано» — пропуск с причиной из `note`.

    Args:
        effective: Эффективные записи манифеста.

    Returns:
        Список предупреждений «S-NNN: не прочитано — причина».
    """
    warnings: list[str] = []
    for sid in sorted(effective):
        entry = effective[sid]
        if str(entry.get("status") or "").strip() == "не прочитано":
            note = str(entry.get("note") or "").strip() or "причина не указана"
            warnings.append(f"{sid}: не прочитано — {note}")
    return warnings


def review_run_sources(run_dir: Path) -> list[SourceReview]:
    """Сверить записанный `sha256` источников с текущими файлами (PFA-2.2).

    Пересмотр не перезапускает модель: это сравнение хешей. Изменённый
    файл — основание устарело, сигнал человеку (вывод сам не обновляется).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Результаты по источникам в порядке `source_id` (пусто, если папки
        `sources/` нет).
    """
    sources = sources_dir(run_dir)
    if not sources.is_dir():
        return []
    manifest = sources / MANIFEST_NAME
    if not manifest.is_file():
        return []
    entries, _parse_problems = _parse_manifest(manifest)
    problems: list[str] = []
    effective = _effective_entries(entries, problems)
    reviews: list[SourceReview] = []
    for sid in sorted(effective):
        entry = effective[sid]
        file_field = str(entry.get("file") or "")
        recorded = str(entry.get("sha256") or "")
        target = sources / file_field if file_field else None
        actual = (
            sha256_bytes(target.read_bytes())
            if target is not None and target.is_file()
            else ""
        )
        changed = bool(recorded) and actual.lower() != recorded.lower()
        reviews.append(
            SourceReview(
                source_id=sid,
                file=file_field,
                recorded=recorded,
                actual=actual,
                changed=changed,
            )
        )
    return reviews


#: Имя генерируемого оглавления источников (внутри `sources/`).
INDEX_NAME = "index.md"


def _index_cell(value: str) -> str:
    """Ячейка markdown-таблицы: без переводов строк и с экранированной `|`."""
    return " ".join(value.split()).replace("|", "\\|")


def _artifact_usage(run_dir: Path) -> dict[str, list[str]]:
    """Карта «source_id → файлы артефактов, где он упомянут» (`.md` в корне).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Отображение «S-NNN → отсортированные имена файлов».
    """
    usage: dict[str, set[str]] = {}
    for path in sorted(run_dir.glob("*.md")):
        for ref in _REF_RE.findall(path.read_text(encoding="utf-8")):
            usage.setdefault(ref, set()).add(path.name)
    return {sid: sorted(names) for sid, names in usage.items()}


def render_sources_index(run_dir: Path) -> str:
    """Собрать `sources/index.md` из манифеста и ссылок `S-*` (PFA-2.3).

    Строка на источник (последняя запись по id действует): id, название,
    дата, статус и где использован (файлы артефактов со ссылкой `S-NNN`).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Markdown-таблица; пустая строка, если манифеста нет или он пуст.
    """
    sources = sources_dir(run_dir)
    manifest = sources / MANIFEST_NAME
    if not manifest.is_file():
        return ""
    entries, _parse_problems = _parse_manifest(manifest)
    problems: list[str] = []
    effective = _effective_entries(entries, problems)
    if not effective:
        return ""
    usage = _artifact_usage(run_dir)
    lines = [
        "# Оглавление источников",
        "",
        "> Генерируется из `sources/manifest.jsonl` (`make sources-index RUN=<run-id>`).",
        "> Не править вручную: источник истины — манифест.",
        "",
        "| ID | Название | Дата | Статус | Где использован |",
        "|---|---|---|---|---|",
    ]
    for sid in sorted(effective):
        entry = effective[sid]
        title = str(entry.get("title") or "").strip()
        if not title:
            file_field = str(entry.get("file") or "").strip()
            title = (
                Path(file_field).name
                if file_field
                else (str(entry.get("url") or "").strip() or "—")
            )
        date = str(entry.get("retrieved") or "").strip() or "—"
        status = str(entry.get("status") or "").strip() or "—"
        used_in = ", ".join(usage.get(sid, [])) or "—"
        lines.append(
            f"| `{sid}` | {_index_cell(title)} | {_index_cell(date)} "
            f"| {_index_cell(status)} | {_index_cell(used_in)} |"
        )
    return "\n".join(lines) + "\n"


def write_sources_index(run_dir: Path) -> tuple[Path | None, bool]:
    """Записать `sources/index.md` (только если содержимое изменилось).

    Идемпотентность: без изменений манифеста/ссылок файл не переписывается.

    Args:
        run_dir: Каталог прогона.

    Returns:
        Пара «путь к index.md или None» и «файл изменён».
    """
    content = render_sources_index(run_dir)
    if not content:
        return None, False
    path = sources_dir(run_dir) / INDEX_NAME
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return path, False
    path.write_text(content, encoding="utf-8")
    return path, True


def check_run_sources(run_dir: Path) -> SourcesCheckResult:
    """Проверить источники прогона.

    Args:
        run_dir: Каталог прогона.

    Returns:
        Результат проверки (проблемы, пропуски, счётчики).
    """
    sources = sources_dir(run_dir)
    if not sources.is_dir():
        return SourcesCheckResult(run_dir, True, [], [], 0, 0)

    manifest = sources / MANIFEST_NAME
    if not manifest.is_file():
        return SourcesCheckResult(
            run_dir, False, ["sources/manifest.jsonl отсутствует"], [], 0, 0
        )

    problems: list[str] = []
    entries, parse_problems = _parse_manifest(manifest)
    problems.extend(parse_problems)
    effective = _effective_entries(entries, problems)
    for entry in effective.values():
        _check_entry(entry, sources, problems)
    total_refs, ref_problems = _artifact_references(run_dir, set(effective))
    problems.extend(ref_problems)
    quotes_checked, quotes_confirmed, quote_problems = _quote_checks(run_dir, sources, effective)
    problems.extend(quote_problems)
    warnings = _orphans(sources, effective) + _unread_warnings(effective)
    return SourcesCheckResult(
        run_dir=run_dir,
        skipped=False,
        problems=problems,
        warnings=warnings,
        sources=len(effective),
        references=total_refs,
        quotes_checked=quotes_checked,
        quotes_confirmed=quotes_confirmed,
    )

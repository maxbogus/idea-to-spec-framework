"""Запись источника в append-only манифест (PFA-0.2).

Зачем. Источник без происхождения — не основание: по нему нельзя понять,
откуда взята цифра, когда получена и не изменилась ли она. Контракт папки
описан в `templates/sources-readme.md`: `sources/manifest.jsonl` — одна запись
JSON на строку, append-only; сами файлы источников лежат в `sources/raw/`.

Здесь одна запись и только добавление:

- `record_file` — скопировать файл в `sources/raw/<id><ext>` и записать;
- `record_url` — проверить `robots.txt` (`urllib.robotparser`), скачать
  страницу в `sources/raw/<id>.md` и только потом записать;
- `source_id` — следующий свободный `S-NNN` (или явный, если он свободен);
- `sha256` считается по байтам сохранённого файла.

Инварианты (проверяются тестами): прошлые строки манифеста не меняются;
занятый `source_id` и существующий `raw/<id>` не перезаписываются — ошибка с
понятным текстом; внешний источник (`url` непустой) получает статус не выше
«требует проверки» — что за страницу отдал поиск, знает только человек.

Модуль на stdlib: сеть только в `record_url`, и её можно подменить
(`robot_parser`, `fetch`) — тесты работают без сети.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Protocol
from urllib.robotparser import RobotFileParser

#: Каталог источников внутри прогона и его части.
SOURCES_DIRNAME = "sources"
MANIFEST_NAME = "manifest.jsonl"
RAW_DIRNAME = "raw"

#: Допустимые статусы записи (словарь из `templates/sources-readme.md`).
ALLOWED_STATUSES: tuple[str, ...] = ("требует проверки", "подтверждено", "не прочитано")
DEFAULT_STATUS = "требует проверки"

#: Формат идентификатора источника: `S-001`, `S-002`, …
SOURCE_ID_RE = re.compile(r"^S-\d{3,}$")

#: Скачиватель страницы: URL → байты.
Fetcher = Callable[[str], bytes]


class RobotsPolicy(Protocol):
    """Политика robots.txt: разрешено ли агенту забирать URL."""

    def can_fetch(self, useragent: str, url: str) -> bool:
        """Разрешён ли сбор `url` для `useragent`."""
        ...


class SourceError(RuntimeError):
    """Ошибка записи источника с человекочитаемой причиной."""


def sources_dir(run_dir: Path) -> Path:
    """Каталог источников прогона (`<run>/sources`).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Путь к `sources/`.
    """
    return run_dir / SOURCES_DIRNAME


def sha256_bytes(data: bytes) -> str:
    """SHA-256 по байтам файла.

    Args:
        data: Содержимое файла.

    Returns:
        Хеш в hex (64 символа).
    """
    return hashlib.sha256(data).hexdigest()


def read_manifest(path: Path) -> list[dict[str, Any]]:
    """Прочитать записи манифеста (пустой файл — пустой список).

    Args:
        path: Путь к `manifest.jsonl`.

    Returns:
        Записи в порядке файла.

    Raises:
        SourceError: Строка манифеста — невалидный JSON или не объект.
    """
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SourceError(f"manifest.jsonl:{line_no}: невалидный JSON ({exc})") from exc
        if not isinstance(parsed, dict):
            raise SourceError(f"manifest.jsonl:{line_no}: ожидался JSON-объект")
        entries.append(parsed)
    return entries


def _raw_names(raw_dir: Path) -> list[str]:
    """Имена файлов в `raw/` (пусто, если каталога нет)."""
    if not raw_dir.is_dir():
        return []
    return sorted(path.name for path in raw_dir.iterdir())


def source_id_taken(source_id: str, entries: list[dict[str, Any]], raw_names: list[str]) -> bool:
    """Занят ли идентификатор источника.

    Занят, если есть в манифесте или в `raw/` уже лежит файл с этим id
    (`raw/S-001.md`, `raw/S-001.pdf`, …) — перезаписывать нельзя.

    Args:
        source_id: Идентификатор вида `S-NNN`.
        entries: Записи манифеста.
        raw_names: Имена файлов в `raw/`.

    Returns:
        True, если id занят.
    """
    if any(str(entry.get("source_id")) == source_id for entry in entries):
        return True
    return any(name == source_id or name.startswith(f"{source_id}.") for name in raw_names)


def next_source_id(entries: list[dict[str, Any]], raw_names: list[str]) -> str:
    """Следующий свободный `S-NNN`.

    Args:
        entries: Записи манифеста.
        raw_names: Имена файлов в `raw/`.

    Returns:
        Минимальный свободный id (`S-001`, `S-002`, …).
    """
    number = 1
    while True:
        candidate = f"S-{number:03d}"
        if not source_id_taken(candidate, entries, raw_names):
            return candidate
        number += 1


def resolve_source_id(
    requested: str | None,
    entries: list[dict[str, Any]],
    raw_names: list[str],
) -> str:
    """Выбрать идентификатор: явный (свободный) или следующий свободный.

    Args:
        requested: Явный `--source-id` или None.
        entries: Записи манифеста.
        raw_names: Имена файлов в `raw/`.

    Returns:
        Идентификатор источника.

    Raises:
        SourceError: Формат неверный или id занят.
    """
    if requested is None:
        return next_source_id(entries, raw_names)
    if not SOURCE_ID_RE.match(requested):
        raise SourceError(f"source_id {requested!r} не в формате S-NNN (например, S-001)")
    if source_id_taken(requested, entries, raw_names):
        raise SourceError(
            f"source_id {requested} занят (есть в манифесте или raw/{requested}…) — "
            "не перезаписываю"
        )
    return requested


def effective_status(status: str, url: str) -> str:
    """Статус записи с правилом «внешний источник не бывает подтверждён».

    Args:
        status: Запрошенный статус.
        url: Адрес источника (пусто для файла).

    Returns:
        Допустимый статус.

    Raises:
        SourceError: Статус вне словаря.
    """
    if status not in ALLOWED_STATUSES:
        raise SourceError(
            f"недопустимый статус {status!r}; допустимо: {', '.join(ALLOWED_STATUSES)}"
        )
    if url and status == "подтверждено":
        return DEFAULT_STATUS
    return status


def _today() -> str:
    """Сегодняшняя дата `ГГГГ-ММ-ДД`."""
    return date.today().isoformat()


def _build_entry(
    source_id: str,
    *,
    file: str,
    url: str,
    retrieved: str,
    kind: str,
    license_: str,
    status: str,
    added_by: str,
    note: str,
    sha256: str,
) -> dict[str, Any]:
    """Собрать запись манифеста в порядке полей контракта."""
    entry: dict[str, Any] = {
        "source_id": source_id,
        "file": file,
        "url": url,
        "retrieved": retrieved,
        "kind": kind,
        "license": license_,
        "sha256": sha256,
        "status": status,
        "added_by": added_by,
    }
    if note:
        entry["note"] = note
    return entry


def append_entry(sources: Path, entry: dict[str, Any]) -> Path:
    """Дописать запись в `manifest.jsonl` (append-only, прошлые строки не трогаем).

    Args:
        sources: Каталог `sources/`.
        entry: Запись манифеста.

    Returns:
        Путь к манифесту.
    """
    sources.mkdir(parents=True, exist_ok=True)
    (sources / RAW_DIRNAME).mkdir(parents=True, exist_ok=True)
    manifest = sources / MANIFEST_NAME
    with manifest.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return manifest


def record_file(
    run_dir: Path,
    path: Path,
    *,
    kind: str = "документ",
    license_: str = "unknown",
    status: str = DEFAULT_STATUS,
    note: str = "",
    added_by: str = "unknown",
    source_id: str | None = None,
    retrieved: str | None = None,
) -> dict[str, Any]:
    """Скопировать файл в `sources/raw/` и записать источник в манифест.

    Args:
        run_dir: Каталог прогона.
        path: Файл источника.
        kind: Вид источника.
        license_: Права на использование.
        status: Статус записи.
        note: Пояснение (необязательно).
        added_by: Кто добавил.
        source_id: Явный `S-NNN` (None — следующий свободный).
        retrieved: Дата получения `ГГГГ-ММ-ДД` (None — сегодня).

    Returns:
        Записанная запись манифеста.

    Raises:
        SourceError: Файла нет, id занят или `raw/<id>` уже существует.
    """
    source = Path(path)
    if not source.is_file():
        raise SourceError(f"файл не найден: {source}")
    sources = sources_dir(run_dir)
    raw_dir = sources / RAW_DIRNAME
    entries = read_manifest(sources / MANIFEST_NAME)
    raw_names = _raw_names(raw_dir)
    sid = resolve_source_id(source_id, entries, raw_names)
    target_name = f"{sid}{source.suffix or '.md'}"
    target = raw_dir / target_name
    if target.exists():
        raise SourceError(f"raw/{target_name} уже существует — не перезаписываю")
    data = source.read_bytes()
    raw_dir.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    entry = _build_entry(
        sid,
        file=f"{RAW_DIRNAME}/{target_name}",
        url="",
        retrieved=retrieved or _today(),
        kind=kind,
        license_=license_,
        status=effective_status(status, ""),
        added_by=added_by,
        note=note,
        sha256=sha256_bytes(data),
    )
    append_entry(sources, entry)
    return entry


def _default_robot_parser(url: str) -> RobotFileParser:
    """Собрать `RobotFileParser` для `robots.txt` хоста URL."""
    parts = urllib.parse.urlsplit(url)
    robots_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))
    robots = RobotFileParser()
    robots.set_url(robots_url)
    robots.read()
    return robots


def _default_fetch(url: str) -> bytes:
    """Скачать страницу по URL (сеть — только по явной команде)."""
    with urllib.request.urlopen(url, timeout=60) as response:
        return bytes(response.read())


def record_url(
    run_dir: Path,
    url: str,
    *,
    kind: str = "документ",
    license_: str = "unknown",
    status: str = DEFAULT_STATUS,
    note: str = "",
    added_by: str = "unknown",
    source_id: str | None = None,
    retrieved: str | None = None,
    robot_parser: RobotsPolicy | None = None,
    fetch: Fetcher | None = None,
) -> dict[str, Any]:
    """Проверить robots.txt, скачать страницу в `sources/raw/<id>.md` и записать.

    Запрещённая `robots.txt` страница не сохраняется и в манифест не попадает:
    сначала проверка, потом файл, только потом запись.

    Args:
        run_dir: Каталог прогона.
        url: Адрес страницы.
        kind: Вид источника.
        license_: Права на использование.
        status: Статус записи (внешний источник — не выше «требует проверки»).
        note: Пояснение (необязательно).
        added_by: Кто добавил.
        source_id: Явный `S-NNN` (None — следующий свободный).
        retrieved: Дата получения `ГГГГ-ММ-ДД` (None — сегодня).
        robot_parser: Подменённый парсер robots.txt (тесты — без сети).
        fetch: Подменённый скачиватель (тесты — без сети).

    Returns:
        Записанная запись манифеста.

    Raises:
        SourceError: Пустой url, robots.txt запрещает, id занят, файл уже есть
            или сеть недоступна.
    """
    if not url:
        raise SourceError("пустой url")
    robots = robot_parser if robot_parser is not None else _default_robot_parser(url)
    if not robots.can_fetch("*", url):
        raise SourceError(f"robots.txt запрещает сбор страницы: {url}")
    sources = sources_dir(run_dir)
    raw_dir = sources / RAW_DIRNAME
    entries = read_manifest(sources / MANIFEST_NAME)
    raw_names = _raw_names(raw_dir)
    sid = resolve_source_id(source_id, entries, raw_names)
    target_name = f"{sid}.md"
    target = raw_dir / target_name
    if target.exists():
        raise SourceError(f"raw/{target_name} уже существует — не перезаписываю")
    fetcher = fetch if fetch is not None else _default_fetch
    try:
        data = fetcher(url)
    except OSError as exc:
        raise SourceError(f"не удалось скачать {url}: {exc}") from exc
    raw_dir.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    entry = _build_entry(
        sid,
        file=f"{RAW_DIRNAME}/{target_name}",
        url=url,
        retrieved=retrieved or _today(),
        kind=kind,
        license_=license_,
        status=effective_status(status, url),
        added_by=added_by,
        note=note,
        sha256=sha256_bytes(data),
    )
    append_entry(sources, entry)
    return entry

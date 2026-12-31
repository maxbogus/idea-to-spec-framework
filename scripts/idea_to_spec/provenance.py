"""Шапка провенанса отчёта прогона (PFA-2.1).

Зачем. По отчёту нельзя понять, каким кодом и какими промптами получен
вердикт: документ не воспроизводим. Шапка фиксирует версию фреймворка,
`sha256` манифеста источников и `sha256` реестра промптов ролей.

Модуль на stdlib: версия читается из `pyproject.toml` (`tomllib`), хеши — по
байтам файлов. Шапка не заменяет ссылку на коммит в traceability-матрице.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from pathlib import Path
from typing import Any, cast

from idea_to_spec.paths import REPO_ROOT

#: Манифест источников и реестр хешей промптов относительно их корней.
MANIFEST_RELATIVE = Path("sources") / "manifest.jsonl"
PROMPT_HASHES_RELATIVE = Path("prompts") / "prompt-hashes.json"

#: Подписи полей шапки (по ним проверяется наличие и заполненность).
VERSION_LABEL = "Версия фреймворка"
MANIFEST_LABEL = "sha256 манифеста источников"
PROMPTS_LABEL = "sha256 промптов"
DATE_LABEL = "Дата"

#: Обязательные поля шапки (дата — желательна, но не входит в проверку).
REQUIRED_LABELS: tuple[str, ...] = (VERSION_LABEL, MANIFEST_LABEL, PROMPTS_LABEL)

#: Значение-заглушка (шаблон не заполнен): `<...>`, тире, многоточие, tbd.
_PLACEHOLDER_RE = re.compile(r"^(?:<[^>]*>|—|-|\.\.\.|…|tbd|todo|заполнить)$", re.I)


def _sha256_file(path: Path) -> str:
    """SHA-256 по байтам файла (пустая строка, если файла нет)."""
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def framework_version(root: Path | None = None) -> str:
    """Версия фреймворка из `pyproject.toml`.

    Args:
        root: Корень репозитория (по умолчанию — репозиторий пакета).

    Returns:
        Строка версии или пустая строка, если её не удалось прочитать.
    """
    base = root or REPO_ROOT
    path = base / "pyproject.toml"
    if not path.is_file():
        return ""
    try:
        data: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError:
        return ""
    project = data.get("project")
    if not isinstance(project, dict):
        return ""
    version = cast(dict[str, Any], project).get("version")
    return str(version) if version else ""


def manifest_sha256(run_dir: Path) -> str:
    """SHA-256 манифеста источников прогона (`sources/manifest.jsonl`).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Хеш в hex или пустая строка, если манифеста нет.
    """
    return _sha256_file(Path(run_dir) / MANIFEST_RELATIVE)


def prompts_sha256(root: Path | None = None) -> str:
    """SHA-256 реестра хешей промптов ролей (`prompts/prompt-hashes.json`).

    Args:
        root: Корень репозитория (по умолчанию — репозиторий пакета).

    Returns:
        Хеш в hex или пустая строка, если реестра нет.
    """
    base = root or REPO_ROOT
    return _sha256_file(base / PROMPT_HASHES_RELATIVE)


def render_provenance_section(
    run_dir: Path,
    root: Path | None = None,
    date: str = "",
) -> str:
    """Собрать раздел «Провенанс» с подставленными значениями.

    Args:
        run_dir: Каталог прогона (для хеша манифеста).
        root: Корень репозитория (для версии и хеша промптов).
        date: Дата выпуска отчёта `ГГГГ-ММ-ДД` (по умолчанию — пусто).

    Returns:
        Markdown-таблица шапки провенанса.
    """
    base = root or REPO_ROOT
    manifest = manifest_sha256(run_dir) or "—"
    return "\n".join(
        [
            "## Провенанс",
            "",
            "| Поле | Значение |",
            "|---|---|",
            f"| {VERSION_LABEL} | `{framework_version(base)}` |",
            f"| {MANIFEST_LABEL} | `{manifest}` |",
            f"| {PROMPTS_LABEL} | `{prompts_sha256(base)}` |",
            f"| {DATE_LABEL} | `{date}` |",
        ]
    )


def _table_value(text: str, label: str) -> str | None:
    """Значение строки таблицы по подписи поля (`| label | value |`)."""
    pattern = re.compile(rf"^\|\s*{re.escape(label)}\s*\|\s*(.*?)\s*\|\s*$", re.M)
    match = pattern.search(text)
    return match.group(1) if match else None


def _is_placeholder(value: str) -> bool:
    """Значение — заглушка шаблона (или пустое)."""
    cleaned = value.strip().strip("`").strip()
    if not cleaned:
        return True
    return bool(_PLACEHOLDER_RE.match(cleaned))


def has_provenance_header(text: str) -> bool:
    """Есть ли в тексте заполненная шапка провенанса.

    Проверяются три обязательных поля: версия фреймворка, sha256 манифеста
    источников и sha256 промптов. Значение-заглушка (`<...>`, `—`) считается
    отсутствующей шапкой: шаблон — не провенанс.

    Args:
        text: Содержимое отчёта (run-report.md или validation-report.md).

    Returns:
        True, если все обязательные поля шапки заполнены.
    """
    values = [_table_value(text, label) for label in REQUIRED_LABELS]
    if any(value is None for value in values):
        return False
    return not any(_is_placeholder(str(value)) for value in values)

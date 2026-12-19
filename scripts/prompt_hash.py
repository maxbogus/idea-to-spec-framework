"""Хеш целостности промпта роли (SHA-256 по файлу промпта).

Зачем. Промпт роли длинный, и при передаче модели он может обрезаться
(контекстное окно, ошибка сборки входа). Чтобы прогон не продолжался на
усечённом промпте, каждый промпт роли несёт хеш своего тела. Роль обязана
вернуть этот хеш в поле `prompt_hash` ответа, а следующая роль (оркестратор)
сверяет его с ожидаемым. Несовпадение — «в роль попал не весь промпт».

Хеш считается по байтам файла промпта (UTF-8, без BOM, переводы строк
нормализованы к LF): правка CRLF не должна менять подпись. Значение живёт в
реестре `prompts/prompt-hashes.json`, который этот же скрипт пересобирает
(`--write`) и сверяет с файлами (`--check`).

Запуск:
    python3 scripts/prompt_hash.py --write   # пересобрать реестр
    python3 scripts/prompt_hash.py --check   # сверить реестр с файлами
    python3 scripts/prompt_hash.py --json    # машинный выход
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

#: Путь реестра хешей и источника схем ролей (от корня репозитория).
MANIFEST_PATH = Path("prompts") / "prompt-hashes.json"
SCHEMAS_PATH = Path("prompts") / "schemas.yaml"


def _root() -> Path:
    """Корень репозитория: каталог скрипта — `scripts/`, корень — на уровень выше."""
    return Path(__file__).resolve().parent.parent


def normalize(text: str) -> str:
    """Привести текст промпта к каноническому виду для хеширования.

    Args:
        text: Сырой текст файла.

    Returns:
        Текст без BOM и с переводами строк LF.
    """
    if text.startswith("\ufeff"):
        text = text[len("\ufeff") :]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def hash_prompt(path: Path) -> str:
    """SHA-256 промпта по байтам нормализованного файла.

    Args:
        path: Путь к файлу промпта.

    Returns:
        Шестнадцатеричная строка из 64 символов.
    """
    return hashlib.sha256(normalize(path.read_text(encoding="utf-8")).encode("utf-8")).hexdigest()


def role_prompts(root: Path) -> dict[str, str]:
    """Собрать «роль → путь промпта» из `prompts/schemas.yaml`.

    Args:
        root: Корень репозитория.

    Returns:
        Отображение имени роли на путь промпта (от корня репозитория).

    Raises:
        ValueError: Файл схем отсутствует или структура неверна.
    """
    path = root / SCHEMAS_PATH
    if not path.is_file():
        raise ValueError(f"нет файла схем: {SCHEMAS_PATH.as_posix()}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    roles = data.get("roles") if isinstance(data, dict) else None
    if not isinstance(roles, dict):
        raise ValueError(f"{SCHEMAS_PATH.as_posix()}: нет секции roles")
    result: dict[str, str] = {}
    for role, spec in roles.items():
        prompt = spec.get("prompt") if isinstance(spec, dict) else None
        if isinstance(prompt, str) and prompt:
            result[str(role)] = prompt
    return result


def expected_hashes(root: Path) -> dict[str, str]:
    """Ожидаемые хеши всех промптов ролей.

    Args:
        root: Корень репозитория.

    Returns:
        Отображение «роль → SHA-256», отсортированное по имени роли.
    """
    return {role: hash_prompt(root / rel) for role, rel in sorted(role_prompts(root).items())}


def write_manifest(root: Path) -> dict[str, str]:
    """Пересобрать реестр хешей на диске.

    Args:
        root: Корень репозитория.

    Returns:
        Текущие ожидаемые хеши.
    """
    hashes = expected_hashes(root)
    payload = {"version": 1, "prompts": hashes}
    path = root / MANIFEST_PATH
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return hashes


def check_manifest(root: Path) -> list[str]:
    """Сверить реестр хешей с файлами промптов.

    Args:
        root: Корень репозитория.

    Returns:
        Список проблем (пустой, если реестр актуален).
    """
    path = root / MANIFEST_PATH
    if not path.is_file():
        return [f"нет реестра {MANIFEST_PATH.as_posix()} — запустите --write"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return [f"{MANIFEST_PATH.as_posix()}: невалидный JSON ({error})"]
    stored = data.get("prompts") if isinstance(data, dict) else None
    if not isinstance(stored, dict):
        return [f"{MANIFEST_PATH.as_posix()}: нет секции prompts"]

    expected = expected_hashes(root)
    problems: list[str] = []
    for role in sorted(expected):
        if role not in stored:
            problems.append(f"роль «{role}» отсутствует в реестре")
        elif stored[role] != expected[role]:
            problems.append(f"хеш роли «{role}» устарел: промпт изменён — запустите --write")
    for role in sorted(stored):
        if role not in expected:
            problems.append(f"в реестре есть роль «{role}», которой нет в схемах")
    return problems


def verify_reported(role: str, reported: str, root: Path | None = None) -> bool:
    """Сверить хеш, заявленный ролью, с ожидаемым.

    Args:
        role: Имя роли.
        reported: Значение `prompt_hash` из ответа роли.
        root: Корень репозитория (по умолчанию — корень скрипта).

    Returns:
        True, если заявленный хеш совпадает с ожидаемым.
    """
    base = root or _root()
    try:
        expected = expected_hashes(base)
    except (OSError, ValueError, yaml.YAMLError):
        return False
    return role in expected and reported == expected[role]


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — реестр согласован; 1 — есть расхождения; 2 — неверные аргументы.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="пересобрать реестр хешей")
    parser.add_argument("--check", action="store_true", help="сверить реестр с файлами")
    parser.add_argument(
        "--json", action="store_true", help="машинный выход: schema_version, ok, prompts, problems"
    )
    args = parser.parse_args(argv)

    root = _root()
    if args.write:
        hashes = write_manifest(root)
        print(f"prompt-hashes.json: записано {len(hashes)} ролей")
        return 0

    problems = check_manifest(root)
    if args.json:
        try:
            hashes = expected_hashes(root)
        except (OSError, ValueError, yaml.YAMLError) as error:
            hashes = {}
            problems.append(str(error))
        print(
            json.dumps(
                {
                    "schema_version": "1",
                    "ok": not problems,
                    "prompts": hashes,
                    "problems": problems,
                },
                ensure_ascii=False,
            )
        )
        return 0 if not problems else 1

    if problems:
        print("check-prompt-hash: FAILED")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("check-prompt-hash: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

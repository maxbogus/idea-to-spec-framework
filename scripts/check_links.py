"""Разрешение ссылок колонки «Коммит / тест» в матрице трассировки (P7).

Зачем. `check_run` требует, чтобы у статуса `implemented`/`verified` была
ссылка на коммит или тест (P7), но проверить саму ссылку он не может: он читает
только каталог прогона, без git и без файлов проекта. Операции «коммит
существует» и «файл теста на месте» требуют репозитория, поэтому это отдельный
гейт.

Границы проверки. Резолвится ровно то, что написано в ячейке: sha (7–40 hex) —
через `git cat-file -e`, путь с известным расширением — через `Path.exists()`.
Слова без расширения (`Makefile`), каталоги (`templates/`) и заголовки разделов
(`§eval`) не проверяются: угадывать «путь это или текст» дороже, чем польза от
такой находки.

Режим. Report-only, как `check-policy` и `check-dor`: находки печатаются, код
возврата 0. `--strict` даёт 1. Без `--repo`, без git и без матрицы гейт
печатает `skipped` и сборку не роняет: спека может быть экспортирована без
репозитория, а shallow clone не содержит старых коммитов — красный гейт там был
бы ложным.

Запуск: `make check-links RUN=auto-004 REPO=../my-project` или
`python3 scripts/check_links.py output/auto-004 --repo ../my-project [--strict]`.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

#: Корень репозитория: `check_run` лежит рядом со `scripts/`, а не в пакете.
_REPO_DIR = str(Path(__file__).resolve().parent.parent)
if _REPO_DIR not in sys.path:
    sys.path.insert(0, _REPO_DIR)

from check_run import (  # noqa: E402
    _EVIDENCE_HEADERS,
    ID_PATTERNS,
    _column_index,
    _matrix_header,
    _rows,
)

#: Матрица трассировки — источник ссылок.
MATRIX = "traceability-matrix.md"
#: Разделители ссылок внутри ячейки: запятая, точка с запятой, средняя точка, §.
_REF_SPLIT_RE: re.Pattern[str] = re.compile(r"[,;·§]")
#: Короткий или полный hex-sha коммита.
_COMMIT_RE: re.Pattern[str] = re.compile(r"[0-9a-f]{7,40}")
#: Расширения, по которым ячейка считается ссылкой на файл.
_FILE_SUFFIXES: frozenset[str] = frozenset(
    {
        ".py",
        ".sh",
        ".md",
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
        ".mmd",
        ".bpmn",
        ".toml",
        ".js",
        ".ts",
    }
)


def _refs(cell: str) -> tuple[list[str], list[str]]:
    """Вытащить из ячейки «Коммит / тест» коммиты и пути к файлам.

    Args:
        cell: Содержимое ячейки (с обратными кавычками или без них).

    Returns:
        Пары списков: (коммиты, пути). Прочие токены отбрасываются.
    """
    commits: list[str] = []
    paths: list[str] = []
    for token in _REF_SPLIT_RE.split(cell):
        value = token.strip().strip("`").strip()
        if not value:
            continue
        if _COMMIT_RE.fullmatch(value):
            commits.append(value)
        elif Path(value).suffix in _FILE_SUFFIXES:
            paths.append(value)
    return commits, paths


def _git(repo: Path, *args: str) -> bool:
    """Выполнить git-команду в репозитории и вернуть, успешна ли она.

    Args:
        repo: Корень репозитория проекта.
        args: Аргументы git (без самого `git`).

    Returns:
        ``True`` если команда завершилась с кодом 0; ``False`` при ошибке или
        отсутствии git в системе.
    """
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return False
    return completed.returncode == 0


def _is_repo(repo: Path) -> bool:
    """Проверить, что каталог — корень git-репозитория (или его подкаталог)."""
    return repo.is_dir() and _git(repo, "rev-parse", "--git-dir")


def _commit_exists(repo: Path, sha: str) -> bool:
    """Проверить, что объект коммита с таким sha есть в репозитории."""
    return _git(repo, "cat-file", "-e", f"{sha}^{{commit}}")


def check_links(run_dir: Path, repo: Path) -> tuple[list[str], str | None]:
    """Найти ссылки матрицы, которые не резолвятся в репозитории.

    Args:
        run_dir: Каталог прогона (`output/<run-id>` или `specs/<run-id>`).
        repo: Корень репозитория проекта, где живут коммиты и тесты.

    Returns:
        Пары (проблемы, причина пропуска). Если причина не ``None``, проверка
        не выполнялась (нет матрицы, нет репозитория, нет git) и проблем нет.
    """
    matrix = run_dir / MATRIX
    if not matrix.is_file():
        return [], f"нет {MATRIX} в {run_dir}"
    if not repo.is_dir():
        return [], f"нет каталога репозитория: {repo}"
    if not _is_repo(repo):
        return [], f"не git-репозиторий (или git недоступен): {repo}"

    rows = _rows(matrix.read_text(encoding="utf-8"))
    header = _matrix_header(rows)
    if header is None:
        return [], f"шапка матрицы не найдена в {matrix}"
    evidence_at = _column_index(header, _EVIDENCE_HEADERS)
    if evidence_at is None:
        return [], "в матрице нет колонки «Коммит / тест»"

    problems: list[str] = []
    # Кэш: одна и та же ссылка встречается в нескольких строках.
    checked: dict[str, bool] = {}
    for cells in rows:
        if not cells or cells is header:
            continue
        refs = sorted(set(ID_PATTERNS["FR"].findall(" | ".join(cells))))
        if not refs:
            continue
        cell = cells[evidence_at] if evidence_at < len(cells) else ""
        commits, paths = _refs(cell)
        for sha in commits:
            if sha not in checked:
                checked[sha] = _commit_exists(repo, sha)
            if not checked[sha]:
                for fr in refs:
                    problems.append(f"{fr}: коммита `{sha}` нет в {repo}")
        for path in paths:
            if not (repo / path).exists():
                for fr in refs:
                    problems.append(f"{fr}: файла `{path}` нет в {repo}")
    return problems, None


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки; по умолчанию — `sys.argv[1:]`.

    Returns:
        0 — проблем нет, либо режим без `--strict`, либо проверка пропущена;
        1 — есть проблемы и `--strict`.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="каталог прогона (output/<run-id>)")
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="корень репозитория проекта (обязателен для проверки)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 при нерезолвящихся ссылках",
    )
    args = parser.parse_args(argv)

    run_dir = Path(args.run_dir)
    repo: Path | None = args.repo
    if repo is None:
        print(f"check-links: skipped ({run_dir}) — не указан --repo: ссылки не с чем сверять")
        return 0

    problems, skipped = check_links(run_dir, repo)
    if skipped is not None:
        print(f"check-links: skipped ({run_dir}) — {skipped}")
        return 0

    if problems:
        print(f"check-links: требует внимания ({run_dir}, repo={repo}) — {len(problems)} проблем:")
        for problem in problems:
            print(f"  - {problem}")
        if args.strict:
            print("check-links: STRICT=1 — гейт не пройден")
            return 1
        return 0

    print(f"check-links: OK ({run_dir}, repo={repo})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

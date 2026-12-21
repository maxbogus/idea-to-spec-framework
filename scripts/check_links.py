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
возврата 0. `--strict` даёт 1; в CI (переменная `CI` истинна) строгий режим
включается сам — битая ссылка роняет сборку потребителя. Вне CI по умолчанию
мягкий режим, чтобы черновой прогон не блокировался.

Два источника ссылок:
- `--repo <path>` — рабочий каталог проекта (как раньше): sha через
  `git cat-file`, файлы через ФС.
- `--git <remote>` — удалённый репозиторий (URL или путь), БЕЗ полного клона:
  коммиты резолвятся по вершинам `git ls-remote` или точечным
  `git fetch --depth=1 <sha>`, файлы — по дереву HEAD через `git ls-tree`.

Без `--repo`/`--git`, без git и без матрицы гейт печатает `skipped` и сборку не
роняет: спека может быть экспортирована без репозитория, а недоступный
удалённый или старый коммит — ещё не доказательство дефекта.

Запуск: `make check-links RUN=auto-004 REPO=../my-project` (или
`GIT=<remote>`) или
`python3 scripts/check_links.py output/auto-004 (--repo P | --git R) [--strict]`.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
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


def _ls_remote(remote: str) -> dict[str, str] | None:
    """Список ссылок удалённого репозитория: ``{имя_ref: sha}``.

    Args:
        remote: URL или локальный путь git-репозитория.

    Returns:
        Словарь ссылок или ``None``, если remote недоступен или git не найден.
    """
    try:
        completed = subprocess.run(
            ["git", "ls-remote", remote],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    refs: dict[str, str] = {}
    for line in completed.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            refs[parts[1]] = parts[0]
    return refs


class _RemoteProbe:
    """Временный bare-репозиторий: тянет с удалённого только нужные объекты.

    Полный клон не нужен: коммиты проверяются по вершинам `ls-remote` или
    точечным `fetch --depth=1 <sha>`, дерево HEAD — одним точечным fetch.
    """

    def __init__(self, remote: str) -> None:
        self.remote = remote
        self._tmp = tempfile.TemporaryDirectory(prefix="itsf-links-")
        self.dir = Path(self._tmp.name)
        subprocess.run(
            ["git", "init", "-q", "--bare", str(self.dir)],
            capture_output=True,
            text=True,
            check=True,
        )
        self._refs: dict[str, str] | None = None
        self._fetched: set[str] = set()
        self._head_paths: set[str] | None = None

    def close(self) -> None:
        """Удалить временный объектный склад."""
        self._tmp.cleanup()

    def refs(self) -> dict[str, str] | None:
        """Ссылки удалённого (кэшируются) или ``None``, если он недоступен."""
        if self._refs is None:
            self._refs = _ls_remote(self.remote)
        return self._refs

    def _fetch(self, sha: str) -> bool:
        """Точечно подтянуть один коммит по полному sha (без истории)."""
        if sha in self._fetched:
            return True
        try:
            completed = subprocess.run(
                ["git", "-C", str(self.dir), "fetch", "--depth=1", "--quiet", self.remote, sha],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return False
        if completed.returncode == 0:
            self._fetched.add(sha)
            return True
        return False

    def commit_exists(self, sha: str) -> bool:
        """Есть ли такой коммит на удалённом без полного клона.

        Короткий sha резолвится, только если совпадает с вершиной ветки/тега;
        произвольный не-вершинный коммит требует полного sha (его тянет
        точечный fetch).
        """
        refs = self.refs()
        if refs is None:
            return False
        if any(tip.startswith(sha) for tip in refs.values()):
            return True
        if len(sha) == 40:
            return self._fetch(sha)
        return False

    def head_paths(self) -> set[str] | None:
        """Пути дерева HEAD удалённого репозитория (кэшируются)."""
        if self._head_paths is not None:
            return self._head_paths
        refs = self.refs()
        if refs is None:
            return None
        head = refs.get("HEAD") or refs.get("refs/heads/main") or refs.get("refs/heads/master")
        if head is None:
            heads = sorted(v for k, v in refs.items() if k.startswith("refs/heads/"))
            head = heads[0] if heads else None
        if head is None or not self._fetch(head):
            return None
        completed = subprocess.run(
            ["git", "-C", str(self.dir), "ls-tree", "-r", "--name-only", head],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            return None
        self._head_paths = set(completed.stdout.splitlines())
        return self._head_paths


def check_links_git(run_dir: Path, remote: str) -> tuple[list[str], str | None]:
    """Найти ссылки матрицы, которые не резолвятся на удалённом репозитории.

    Режим без полного клона: коммиты проверяются через `ls-remote`/точечный
    `fetch --depth=1`, файлы — по дереву HEAD удалённого через `git ls-tree`.

    Args:
        run_dir: Каталог прогона (`output/<run-id>` или `specs/<run-id>`).
        remote: URL или локальный путь git-репозитория проекта.

    Returns:
        Пары (проблемы, причина пропуска). Если причина не ``None``, проверка
        не выполнялась (нет матрицы, удалённый недоступен, не получено дерево
        HEAD) и проблем нет.
    """
    collected, skipped = _evidence_refs(run_dir)
    if skipped is not None:
        return [], skipped

    probe = _RemoteProbe(remote)
    try:
        if probe.refs() is None:
            return [], f"удалённый репозиторий недоступен: {remote}"
        head_paths: set[str] | None = None
        if any(paths for _, _, paths in collected):
            head_paths = probe.head_paths()
            if head_paths is None:
                return [], f"не получено дерево HEAD удалённого репозитория: {remote}"

        problems: list[str] = []
        checked: dict[str, bool] = {}
        for refs, commits, paths in collected:
            for sha in commits:
                if sha not in checked:
                    checked[sha] = probe.commit_exists(sha)
                if not checked[sha]:
                    for fr in refs:
                        problems.append(f"{fr}: коммита `{sha}` нет в {remote}")
            for path in paths:
                if head_paths is not None and path not in head_paths:
                    for fr in refs:
                        problems.append(f"{fr}: файла `{path}` нет в {remote}")
        return problems, None
    finally:
        probe.close()


def _in_ci() -> bool:
    """Запущено ли в CI (переменная `CI` истинна)."""
    value = os.environ.get("CI", "").strip().lower()
    return value not in ("", "0", "false", "no")


def _evidence_refs(
    run_dir: Path,
) -> tuple[list[tuple[list[str], list[str], list[str]]], str | None]:
    """Собрать из матрицы строки со ссылками «Коммит / тест».

    Args:
        run_dir: Каталог прогона (`output/<run-id>` или `specs/<run-id>`).

    Returns:
        Пары (строки, причина пропуска). Каждая строка — тройка
        (идентификаторы требований, коммиты, пути). Если причина не ``None``,
        проверять нечего (нет матрицы, шапки или колонки «Коммит / тест»).
    """
    matrix = run_dir / MATRIX
    if not matrix.is_file():
        return [], f"нет {MATRIX} в {run_dir}"
    rows = _rows(matrix.read_text(encoding="utf-8"))
    header = _matrix_header(rows)
    if header is None:
        return [], f"шапка матрицы не найдена в {matrix}"
    evidence_at = _column_index(header, _EVIDENCE_HEADERS)
    if evidence_at is None:
        return [], "в матрице нет колонки «Коммит / тест»"

    collected: list[tuple[list[str], list[str], list[str]]] = []
    for cells in rows:
        if not cells or cells is header:
            continue
        refs = sorted(set(ID_PATTERNS["FR"].findall(" | ".join(cells))))
        if not refs:
            continue
        cell = cells[evidence_at] if evidence_at < len(cells) else ""
        commits, paths = _refs(cell)
        collected.append((refs, commits, paths))
    return collected, None


def check_links(run_dir: Path, repo: Path) -> tuple[list[str], str | None]:
    """Найти ссылки матрицы, которые не резолвятся в рабочем дереве проекта.

    Args:
        run_dir: Каталог прогона (`output/<run-id>` или `specs/<run-id>`).
        repo: Корень репозитория проекта, где живут коммиты и тесты.

    Returns:
        Пары (проблемы, причина пропуска). Если причина не ``None``, проверка
        не выполнялась (нет матрицы, нет репозитория, нет git) и проблем нет.
    """
    collected, skipped = _evidence_refs(run_dir)
    if skipped is not None:
        return [], skipped
    if not repo.is_dir():
        return [], f"нет каталога репозитория: {repo}"
    if not _is_repo(repo):
        return [], f"не git-репозиторий (или git недоступен): {repo}"

    problems: list[str] = []
    # Кэш: одна и та же ссылка встречается в нескольких строках.
    checked: dict[str, bool] = {}
    for refs, commits, paths in collected:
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
        0 — проблем нет, либо мягкий режим, либо проверка пропущена;
        1 — есть проблемы и строгий режим (`--strict` или переменная `CI`).
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="каталог прогона (output/<run-id>)")
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="корень репозитория проекта с рабочим деревом (режим через ФС)",
    )
    parser.add_argument(
        "--git",
        dest="git_remote",
        default=None,
        metavar="REMOTE",
        help="URL/путь git-репозитория: резолвить ссылки без полного клона",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 при нерезолвящихся ссылках (в CI — по умолчанию)",
    )
    args = parser.parse_args(argv)

    run_dir = Path(args.run_dir)
    strict = args.strict or _in_ci()

    if args.git_remote:
        problems, skipped = check_links_git(run_dir, args.git_remote)
        source = f"git={args.git_remote}"
    elif args.repo is not None:
        problems, skipped = check_links(run_dir, args.repo)
        source = f"repo={args.repo}"
    else:
        print(
            f"check-links: skipped ({run_dir}) — не указан --repo/--git: "
            "ссылки не с чем сверять"
        )
        return 0

    if skipped is not None:
        print(f"check-links: skipped ({run_dir}) — {skipped}")
        return 0

    if problems:
        print(f"check-links: требует внимания ({run_dir}, {source}) — {len(problems)} проблем:")
        for problem in problems:
            print(f"  - {problem}")
        if strict:
            print("check-links: STRICT=1 — гейт не пройден")
            return 1
        return 0

    print(f"check-links: OK ({run_dir}, {source})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Разрешение ссылок «Коммит / тест» в репозитории проекта (`scripts/check_links.py`).

Зачем. `check_run` (P7) требует, чтобы у `implemented`/`verified` была ссылка на
коммит или тест, но проверить ссылку не может: он читает только каталог прогона.
Мёртвый sha после `rebase`/`squash` и удалённый файл теста выглядели как
доказательство покрытия. Гейт резолвит их в репозитории проекта.

Границы, зафиксированные тестами: без `--repo`, без git и без матрицы гейт
печатает `skipped` и не роняет сборку (спека может быть экспортирована без
репозитория, shallow clone не знает старых коммитов); находки — report-only,
`--strict` даёт код 1.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from check_links import _refs, check_links, main

#: Матрица: одна строка, которую тесты наполняют ссылками.
HEADER = "| Бизнес-цель | Требование | Коммит / тест | Статус |\n|---|---|---|---|\n"


def _matrix(tmp_path: Path, evidence: str) -> Path:
    """Создать каталог прогона с матрицей из одной строки."""
    run = tmp_path / "run"
    run.mkdir()
    row = f"| G-1 | FR-1 | {evidence} | implemented |\n"
    (run / "traceability-matrix.md").write_text(HEADER + row, encoding="utf-8")
    return run


def _git(root: Path, *args: str) -> str:
    """Выполнить git-команду в root и вернуть stdout."""
    completed = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return completed.stdout.strip()


def _repo_with_commit(tmp_path: Path, test_file: str = "tests/test_x.py") -> Path:
    """Создать git-репозиторий с одним коммитом и файлом теста."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    target = repo / test_file
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("def test_x():\n    assert True\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(
        repo,
        "-c",
        "user.email=t@example.com",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "-m",
        "init",
    )
    return repo


def test_refs_separate_commits_from_paths() -> None:
    """Из ячейки берутся только sha и пути с известным расширением."""
    commits, paths = _refs("`abc1234` · `tests/test_x.py`, Makefile §eval, —")

    assert commits == ["abc1234"]
    assert paths == ["tests/test_x.py"]


def test_resolvable_commit_and_test_are_accepted(tmp_path: Path) -> None:
    """Живой sha и существующий файл теста — проблем нет."""
    repo = _repo_with_commit(tmp_path)
    sha = _git(repo, "rev-parse", "--short=7", "HEAD")
    run = _matrix(tmp_path, f"`{sha}` · `tests/test_x.py`")

    problems, skipped = check_links(run, repo)

    assert skipped is None
    assert problems == []


def test_unknown_commit_is_reported(tmp_path: Path) -> None:
    """Sha, которого нет в истории, — находка гейта."""
    repo = _repo_with_commit(tmp_path)
    run = _matrix(tmp_path, "`deadbee`")

    problems, skipped = check_links(run, repo)

    assert skipped is None
    assert problems and "FR-1" in problems[0] and "deadbee" in problems[0]


def test_missing_test_file_is_reported(tmp_path: Path) -> None:
    """Удалённый файл теста — тоже нерезолвящаяся ссылка."""
    repo = _repo_with_commit(tmp_path)
    run = _matrix(tmp_path, "`tests/test_gone.py`")

    problems, skipped = check_links(run, repo)

    assert skipped is None
    assert problems and "tests/test_gone.py" in problems[0]


def test_matrix_without_evidence_column_is_skipped(tmp_path: Path) -> None:
    """Матрица старого формата: сверять нечего."""
    repo = _repo_with_commit(tmp_path)
    run = tmp_path / "run"
    run.mkdir()
    (run / "traceability-matrix.md").write_text(
        "| Бизнес-цель | Требование |\n|---|---|\n| G-1 | FR-1 |\n", encoding="utf-8"
    )

    problems, skipped = check_links(run, repo)

    assert skipped is not None and "Коммит / тест" in skipped
    assert problems == []


def test_non_git_repo_is_skipped(tmp_path: Path) -> None:
    """Каталог без git не даёт проверить sha — пропуск, не провал."""
    run = _matrix(tmp_path, "`deadbee`")
    plain = tmp_path / "plain"
    plain.mkdir()

    problems, skipped = check_links(run, plain)

    assert skipped is not None and "git" in skipped
    assert problems == []


def test_missing_matrix_is_skipped(tmp_path: Path) -> None:
    """Без матрицы проверять нечего."""
    repo = _repo_with_commit(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()

    problems, skipped = check_links(empty, repo)

    assert skipped is not None and "traceability-matrix.md" in skipped
    assert problems == []


def test_main_skips_without_repo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Без `--repo` гейт не падает и печатает skipped."""
    run = _matrix(tmp_path, "`deadbee`")

    assert main([str(run)]) == 0
    assert "skipped" in capsys.readouterr().out


def test_main_is_report_only_unless_strict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Находка печатается, но код 1 — только с `--strict`."""
    repo = _repo_with_commit(tmp_path)
    run = _matrix(tmp_path, "`deadbee`")

    assert main([str(run), "--repo", str(repo)]) == 0
    assert "deadbee" in capsys.readouterr().out
    assert main([str(run), "--repo", str(repo), "--strict"]) == 1
    assert "STRICT=1" in capsys.readouterr().out


@pytest.mark.skipif(shutil.which("git") is None, reason="git недоступен")
def test_clean_matrix_passes_main(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Матрица без мёртвых ссылок проходит гейт в строгом режиме."""
    repo = _repo_with_commit(tmp_path)
    sha = _git(repo, "rev-parse", "--short=7", "HEAD")
    run = _matrix(tmp_path, f"`{sha}` · `tests/test_x.py`")

    assert main([str(run), "--repo", str(repo), "--strict"]) == 0
    assert "check-links: OK" in capsys.readouterr().out

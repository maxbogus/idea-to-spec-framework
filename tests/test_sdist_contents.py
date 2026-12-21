"""sdist держит паритет с экспортом фреймворка (F062).

Зачем. `DEFAULT_EXCLUDE = (".github", "plan")` обещан экспорту и записан в
`pyproject.toml` как свойство пакета, но сборка sdist его игнорировала: в
публикуемый архив уезжали `plan/` (43 файла) и `.github/` (3) — внутренняя
кухня плана и CI.

Вторая половина — обратная: sdist обязан **сохранять** всё, что перечислено в
`force-include` колеса. `pip install` из sdist собирает колесо из архива, и
если в архиве нет `output/`, сборка падает на `force-include`. Поэтому
исключение нельзя расширять «на глаз»: тест держит обе стороны.
"""

from __future__ import annotations

import shutil
import subprocess
import tarfile
import tomllib
import zipfile
from pathlib import Path

import pytest

from idea_to_spec_framework import DEFAULT_EXCLUDE

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def sdist_members(tmp_path_factory: pytest.TempPathFactory) -> set[str]:
    """Собрать sdist и вернуть имена файлов относительно корня архива."""

    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv не установлен — собрать sdist нечем")
    out = tmp_path_factory.mktemp("sdist")
    completed = subprocess.run(
        [uv, "build", "--sdist", "-o", str(out)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    archives = sorted(out.glob("*.tar.gz"))
    assert len(archives) == 1, f"ожидался один sdist, найдено: {archives}"
    with tarfile.open(archives[0]) as tar:
        return {name.split("/", 1)[1] for name in tar.getnames() if "/" in name}


def test_sdist_excludes_dirs_the_export_excludes(sdist_members: set[str]) -> None:
    """Каталоги из `DEFAULT_EXCLUDE` не попадают в публикуемый sdist."""

    leaked = sorted(
        {member.split("/")[0] for member in sdist_members if member.split("/")[0] in set(DEFAULT_EXCLUDE)}
    )
    assert not leaked, (
        "sdist уносит каталоги, которые экспорт исключает: "
        + ", ".join(leaked)
        + " — добавь их в [tool.hatch.build.targets.sdist] exclude"
    )


def test_sdist_keeps_everything_the_wheel_needs(sdist_members: set[str]) -> None:
    """sdist сохраняет источники `force-include`: иначе колесо из архива не собрать.

    `pip install <sdist>` сначала собирает колесо из распакованного архива.
    Если `force-include` требует каталог, которого в архиве нет, установка из
    sdist ломается — и ломается не у автора, а у потребителя без wheel.
    """

    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    sources = data["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    missing: list[str] = []
    for source in sources:
        path = REPO_ROOT / source
        if not path.is_dir():
            continue
        present = any(
            member == source or member.startswith(f"{source}/") for member in sdist_members
        )
        if not present:
            missing.append(source)
    assert not missing, (
        "sdist не содержит каталогов, которые требует force-include колеса: "
        + ", ".join(sorted(missing))
    )


@pytest.fixture(scope="module")
def wheel_members(tmp_path_factory: pytest.TempPathFactory) -> set[str]:
    """Собрать колесо и вернуть имена файлов архива."""

    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv не установлен — собрать колесо нечем")
    out = tmp_path_factory.mktemp("wheel")
    completed = subprocess.run(
        [uv, "build", "--wheel", "-o", str(out)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    archives = sorted(out.glob("*.whl"))
    assert len(archives) == 1, f"ожидалось одно колесо, найдено: {archives}"
    with zipfile.ZipFile(archives[0]) as wheel:
        return set(wheel.namelist())


def test_infra_is_in_default_exclude() -> None:
    """`infra` (Airflow-стек) — dev-инструмент, исключён из экспорта/пакета."""

    assert "infra" in DEFAULT_EXCLUDE


def test_wheel_excludes_infra(wheel_members: set[str]) -> None:
    """Колесо не уносит `infra/` — это dev-инструмент, а не содержимое пакета."""

    leaked = sorted(name for name in wheel_members if name.startswith("infra/"))
    assert not leaked, "колесо уносит infra/: " + ", ".join(leaked[:5])

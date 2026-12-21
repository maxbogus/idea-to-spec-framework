"""Метаданные пакета: страница PyPI не должна быть пустой (REL-0.3).

Зачем. Имя `idea-to-spec-framework` на PyPI свободно, но публиковать пакет без
`readme` и `[project.urls]` — значит открыть пустую страницу: первый контакт с
проектом выглядит как заброшенный архив. Проверяется не текст в
`pyproject.toml`, а собранный `METADATA` — то, что реально увидит PyPI.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def metadata(tmp_path_factory: pytest.TempPathFactory) -> str:
    """Собрать колесо и вернуть его `METADATA`."""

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
    wheels = sorted(out.glob("*.whl"))
    assert len(wheels) == 1, f"ожидалось одно колесо, найдено: {wheels}"
    with zipfile.ZipFile(wheels[0]) as archive:
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        assert names, "в колесе нет METADATA"
        return archive.read(names[0]).decode("utf-8")


def test_readme_is_shipped_as_long_description(metadata: str) -> None:
    """`readme` объявлен: описание пакета не пустое и размечено как markdown."""

    assert "Description-Content-Type: text/markdown" in metadata
    body = metadata.split("\n\n", 1)[-1]
    assert body.strip(), "длинное описание пустое — страница PyPI будет без README"
    # README переведён на английский (`docs(readme): translate to English`) —
    # принимаем и русские, и английский маркеры темы «идея → спецификация».
    lowered = body.lower()
    assert any(word in lowered for word in ("идея", "спецификац", "specification"))


def test_project_urls_are_declared(metadata: str) -> None:
    """Ссылки на репозиторий и трекер видны со страницы PyPI."""

    urls = [line for line in metadata.splitlines() if line.startswith("Project-URL:")]
    labels = " ".join(urls).lower()
    assert len(urls) >= 3, f"объявлено ссылок: {len(urls)} ({urls})"
    assert "repository" in labels or "source" in labels, urls
    assert "issues" in labels or "tracker" in labels, urls


def test_classifiers_cover_declared_python_range(metadata: str) -> None:
    """Classifiers не расходятся с `requires-python >=3.11,<3.14`."""

    classifiers = [
        line.split(": ", 1)[1]
        for line in metadata.splitlines()
        if line.startswith("Classifier:")
    ]
    joined = "\n".join(classifiers)
    for version in ("3.11", "3.12", "3.13"):
        assert f"Programming Language :: Python :: {version}" in joined, (
            f"нет classifier для Python {version}: {classifiers}"
        )
    # MIT-классификатор не требуется: PEP 639 заменяет его выражением SPDX,
    # и одновременное объявление обоих инструменты считают ошибкой.
    assert any(item.startswith("Topic ::") for item in classifiers), classifiers


def test_license_is_an_spdx_expression(metadata: str) -> None:
    """Лицензия объявлена выражением SPDX, а не таблицей `{ file = ... }`."""

    expressions = [
        line.split(": ", 1)[1]
        for line in metadata.splitlines()
        if line.startswith(("License-Expression:", "License:"))
    ]
    assert expressions, "лицензия не объявлена в метаданных"
    assert any(value.strip() == "MIT" for value in expressions), expressions

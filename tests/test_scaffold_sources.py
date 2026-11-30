"""Контракт папки источников: каркас прогона создаёт `sources/` и не перезаписывает её.

Зачем. Папка источников — единственное место для доказательств: и человек,
и агент кладут документы туда. Если каркас её не создаёт, основания придётся
заводить вручную в каждом прогоне, а контракт (`templates/sources-readme.md`)
разойдётся с тем, что видит модель.

Манифест append-only: повторный `make scaffold` не имеет права переписать
историю записей. README — копия контракта, её правят руками: перезапись
тоже недопустима.

Тесты работают во временном каталоге: в `output/` попадать нельзя —
свежий scaffold там ломает `make check-runs`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from idea_to_spec.paths import REPO_ROOT

#: Каталог шаблонов.
TEMPLATES_DIR = REPO_ROOT / "templates"
#: Шаблон-контракт папки источников.
CONTRACT_TEMPLATE = TEMPLATES_DIR / "sources-readme.md"

#: Обязательные поля записи манифеста — их пишет `record_source.py`.
MANIFEST_FIELDS = (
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


def _scaffold(run_id: str, out_root: Path) -> subprocess.CompletedProcess[str]:
    """Развернуть каркас во временный каталог.

    Args:
        run_id: Идентификатор прогона.
        out_root: Каталог, куда писать прогон.

    Returns:
        Результат запуска скрипта.
    """
    return subprocess.run(
        ["bash", "scripts/scaffold-run.sh", run_id, "base", "", str(out_root)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_scaffold_creates_sources_folder(tmp_path: Path) -> None:
    """Каркас создаёт `sources/` с манифестом, сырыми файлами и контрактом."""
    result = _scaffold("src-test", tmp_path)

    assert result.returncode == 0, result.stderr
    sources = tmp_path / "src-test" / "sources"
    assert sources.is_dir(), "каркас не создал папку sources/"
    assert (sources / "raw").is_dir(), "каркас не создал sources/raw/"
    assert (sources / "manifest.jsonl").is_file(), "каркас не создал манифест"
    assert (sources / "manifest.jsonl").read_text(encoding="utf-8") == "", (
        "манифест должен быть пустым: записи дописывает record_source.py"
    )
    assert (sources / "README.md").is_file(), "каркас не скопировал контракт папки"


def test_scaffold_copies_contract_template(tmp_path: Path) -> None:
    """README в прогоне — копия эталона `templates/sources-readme.md`."""
    _scaffold("src-test", tmp_path)

    copied = (tmp_path / "src-test" / "sources" / "README.md").read_text(encoding="utf-8")
    assert copied == CONTRACT_TEMPLATE.read_text(encoding="utf-8")


def test_rescaffold_keeps_manifest_history(tmp_path: Path) -> None:
    """Повторный scaffold не переписывает манифест: история append-only."""
    _scaffold("src-test", tmp_path)
    manifest = tmp_path / "src-test" / "sources" / "manifest.jsonl"
    line = '{"source_id": "S-001", "status": "требует проверки"}\n'
    manifest.write_text(line, encoding="utf-8")

    result = _scaffold("src-test", tmp_path)

    assert result.returncode == 0, result.stderr
    assert manifest.read_text(encoding="utf-8") == line, (
        "повторный scaffold переписал манифест — история записей не переписывается"
    )


def test_rescaffold_keeps_local_readme(tmp_path: Path) -> None:
    """Правки README в прогоне переживают повторный scaffold."""
    _scaffold("src-test", tmp_path)
    readme = tmp_path / "src-test" / "sources" / "README.md"
    readme.write_text("# Правка человека\n", encoding="utf-8")

    result = _scaffold("src-test", tmp_path)

    assert result.returncode == 0, result.stderr
    assert readme.read_text(encoding="utf-8") == "# Правка человека\n", (
        "повторный scaffold перезаписал README прогона"
    )


def test_contract_template_declares_manifest_fields() -> None:
    """Контракт объявляет поля манифеста, статусы и формат якоря."""
    text = CONTRACT_TEMPLATE.read_text(encoding="utf-8")

    for field in MANIFEST_FIELDS:
        assert f"`{field}`" in text, f"в контракте нет поля манифеста `{field}`"
    assert "S-001#p3" in text, "в контракте нет формата якоря S-001#p3"
    for status in ("требует проверки", "подтверждено", "не прочитано"):
        assert status in text, f"в контракте нет статуса `{status}`"


def test_contract_template_is_referenced_by_start_prompt() -> None:
    """Стартовый промпт ссылается на контракт — иначе модель его не увидит."""
    start = (REPO_ROOT / "prompts" / "start.md").read_text(encoding="utf-8")

    assert "templates/sources-readme.md" in start

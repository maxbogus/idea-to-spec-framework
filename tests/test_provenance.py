"""Шапка провенанса в отчётах прогона (PFA-2.1).

Зачем. По отчёту нельзя понять, каким кодом и какими промптами получен
вердикт. Шапка фиксирует версию фреймворка, sha256 манифеста источников и
sha256 промптов ролей; `check_run` предупреждает, если у нового прогона
(`sources/` есть) шапки нет, и пропускает старые прогоны без `sources/`.
"""

from __future__ import annotations

from pathlib import Path

from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.provenance import (
    DATE_LABEL,
    MANIFEST_LABEL,
    PROMPTS_LABEL,
    REQUIRED_LABELS,
    VERSION_LABEL,
    framework_version,
    has_provenance_header,
    manifest_sha256,
    prompts_sha256,
    render_provenance_section,
)
from idea_to_spec.source_manifest import sha256_bytes


def _run(tmp_path: Path, *, with_sources: bool, reports: dict[str, str] | None = None) -> Path:
    """Каталог прогона: опционально `sources/` и отчёты."""
    run = tmp_path / "run"
    run.mkdir()
    if with_sources:
        (run / "sources").mkdir()
        (run / "sources" / "manifest.jsonl").write_text("", encoding="utf-8")
    for name, text in (reports or {}).items():
        (run / name).write_text(text, encoding="utf-8")
    return run


def _placeholder_section() -> str:
    """Шапка с заглушками из шаблона."""
    return (
        "## Провенанс\n\n| Поле | Значение |\n|---|---|\n"
        f"| {VERSION_LABEL} | `<версия>` |\n"
        f"| {MANIFEST_LABEL} | `<sha256>` |\n"
        f"| {PROMPTS_LABEL} | `<sha256>` |\n"
        f"| {DATE_LABEL} | `<ГГГГ-ММ-ДД>` |\n"
    )


def test_templates_declare_provenance_header() -> None:
    """В шаблонах run-report и validation-report есть поля шапки провенанса."""
    for name in ("run-report.md", "validation-report.md"):
        text = (REPO_ROOT / "templates" / name).read_text(encoding="utf-8")
        for label in REQUIRED_LABELS:
            assert label in text, f"{name}: нет поля шапки {label!r}"
        assert DATE_LABEL in text


def test_version_and_prompt_hash_are_available() -> None:
    """Версия фреймворка и sha256 реестра промптов вычисляются."""
    assert framework_version() != ""
    assert len(prompts_sha256()) == 64


def test_manifest_sha256_matches_file_bytes(tmp_path: Path) -> None:
    """sha256 манифеста — по байтам `sources/manifest.jsonl`."""
    run = tmp_path / "run"
    (run / "sources").mkdir(parents=True)
    data = b'{"source_id": "S-001"}\n'
    (run / "sources" / "manifest.jsonl").write_bytes(data)
    assert manifest_sha256(run) == sha256_bytes(data)


def test_rendered_header_is_recognised(tmp_path: Path) -> None:
    """Заполненная шапка распознаётся."""
    run = _run(tmp_path, with_sources=True)
    section = render_provenance_section(run, date="2026-12-31")
    assert has_provenance_header(section)


def test_placeholder_header_is_not_recognised() -> None:
    """Шапка с заглушками считается отсутствующей."""
    assert not has_provenance_header(_placeholder_section())


def test_new_run_without_header_warns(tmp_path: Path) -> None:
    """Новый прогон (`sources/` есть) без шапки — предупреждение."""
    from check_run import provenance_warnings

    run = _run(
        tmp_path,
        with_sources=True,
        reports={"run-report.md": "# Run\n", "validation-report.md": "# Validation\n"},
    )
    warnings = provenance_warnings(run)
    assert any("шапки провенанса" in warning for warning in warnings)


def test_new_run_with_header_does_not_warn(tmp_path: Path) -> None:
    """Новый прогон с заполненной шапкой — без предупреждений."""
    from check_run import provenance_warnings

    run = _run(tmp_path, with_sources=True)
    header = render_provenance_section(run, date="2026-12-31")
    (run / "run-report.md").write_text(f"# Run\n\n{header}\n", encoding="utf-8")
    (run / "validation-report.md").write_text(f"# Validation\n\n{header}\n", encoding="utf-8")
    assert provenance_warnings(run) == []


def test_old_run_without_sources_is_skipped(tmp_path: Path) -> None:
    """Старый прогон без `sources/` пропускается — без предупреждений."""
    from check_run import provenance_warnings

    run = _run(tmp_path, with_sources=False, reports={"run-report.md": "# Run\n"})
    assert provenance_warnings(run) == []

"""Контракт: сборка сводного PDF-документа (scripts/export_pdf.py)."""

from __future__ import annotations

from pathlib import Path

import export_pdf


def test_combined_markdown_orders_md_and_strips_mermaid(tmp_path: Path) -> None:
    """MD идут в каноническом порядке, mermaid вырезан, PNG встроены."""
    run = tmp_path / "auto-x"
    (run / "diagrams").mkdir(parents=True)
    (run / "spec.md").write_text("# Spec\n\nтекст", encoding="utf-8")
    (run / "brief.md").write_text("# Brief\n\nвопрос", encoding="utf-8")
    (run / "cjm.md").write_text(
        "# CJM\n\n## Визуальная лента\n\n```mermaid\nflowchart LR\n  S1 --> S2\n```\n",
        encoding="utf-8",
    )
    (run / "diagrams" / "cjm.png").write_bytes(b"png")

    text, n_md, n_png = export_pdf.build_combined_markdown(run)

    assert n_md == 3
    assert n_png == 1
    assert "flowchart LR" not in text
    assert "диаграмма — см. раздел «Диаграммы»" in text
    assert text.index("# Brief") < text.index("# Spec")
    assert "![cjm](diagrams/cjm.png)" in text
    assert "# Диаграммы — auto-x" in text

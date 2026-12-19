"""Собрать все .md и .png прогона в один PDF.

MD-артефакты рендерятся в HTML через pandoc (GFM-таблицы), PNG-диаграммы
встраиваются в тот же документ; HTML печатается в PDF headless-браузером
(Chrome/Chromium). Новых Python-пакетов не требуется: только pandoc и
headless Chrome. Если Chrome недоступен — fallback на pandoc + xelatex.

Запуск:
    python scripts/export_pdf.py output/auto-006
    make pdf RUN=auto-006
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

#: Канонический порядок разделов в сводном PDF.
MD_ORDER: tuple[str, ...] = (
    "run-report.md",
    "brief.md",
    "personas.md",
    "jtbd.md",
    "business-requirements.md",
    "use-cases.md",
    "functional-requirements.md",
    "nonfunctional-requirements.md",
    "spec.md",
    "data-mapping.md",
    "traceability-matrix.md",
    "risk-register.md",
    "human-oversight-plan.md",
    "raci-matrix.md",
    "resource-plan.md",
    "kanban-board.md",
    "incident-matrix.md",
    "cjm.md",
    "validation-report.md",
    "hallucination-log.md",
    "open-questions.md",
)

#: Порядок PNG-диаграмм в разделе «Диаграммы».
DIAGRAM_ORDER: tuple[str, ...] = (
    "use-case", "sequence", "c4-context", "c4-container", "c4-component",
    "c4-deployment", "er", "dfd-context", "dfd-level1", "dfd-level2",
    "dfd-level3", "bpmn-process", "activity", "gantt", "dependency-graph",
    "cjm", "data-lineage",
)

#: Mermaid-блоки в .md не дублируем: лента уже есть как PNG-диаграмма.
MERMAID_BLOCK_RE: re.Pattern[str] = re.compile(r"```mermaid\b.*?```", re.DOTALL)

CSS = """@page { size: A4; margin: 18mm 14mm; }
body { font-family: "DejaVu Sans", "Noto Sans", Arial, sans-serif; font-size: 11pt; line-height: 1.4; color: #111; }
h1 { break-before: page; }
h1:first-child { break-before: auto; }
h2 { break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; }
th, td { border: 1px solid #999; padding: 3px 5px; vertical-align: top; font-size: 9pt; }
th { background: #eee; }
code, pre { font-family: "DejaVu Sans Mono", monospace; font-size: 9pt; }
pre { white-space: pre-wrap; word-wrap: break-word; }
img { max-width: 100%; height: auto; display: block; margin: 8px auto; }
blockquote { border-left: 3px solid #bbb; margin: 6px 0; padding: 0 8px; color: #555; }
nav#TOC { break-after: page; }
"""


def _md_files(run_dir: Path) -> list[Path]:
    """Markdown-файлы прогона в каноническом порядке (плюс прочие, если есть)."""
    files = [run_dir / name for name in MD_ORDER if (run_dir / name).is_file()]
    seen = {path.name for path in files}
    extra = sorted(p for p in run_dir.glob("*.md") if p.name not in seen)
    return files + extra


def _png_files(run_dir: Path) -> list[Path]:
    """PNG-диаграммы в порядке каталога (плюс прочие, если есть)."""
    diagrams = run_dir / "diagrams"
    if not diagrams.is_dir():
        return []
    present = {path.stem: path for path in diagrams.glob("*.png")}
    ordered = [present[name] for name in DIAGRAM_ORDER if name in present]
    used = {path.name for path in ordered}
    ordered += [p for p in sorted(diagrams.glob("*.png")) if p.name not in used]
    return ordered


def _run_mode(run_dir: Path) -> str:
    """Режим прогона из run-report.md (auto / chat / hybrid), если указан."""
    report = run_dir / "run-report.md"
    if report.is_file():
        match = re.search(r"Режим[:\s]+`?(auto|chat|hybrid)`?", report.read_text(encoding="utf-8"))
        if match:
            return match.group(1)
    return "—"


def _strip_mermaid(text: str) -> str:
    """Убрать mermaid-блоки: диаграмма уже представлена PNG."""
    return MERMAID_BLOCK_RE.sub("_(диаграмма — см. раздел «Диаграммы»)_", text)


def build_combined_markdown(run_dir: Path) -> tuple[str, int, int]:
    """Собрать единый markdown из артефактов и диаграмм.

    Returns:
        (текст, число md-разделов, число png-диаграмм).
    """
    md_files = _md_files(run_dir)
    png_files = _png_files(run_dir)
    stamp = _dt.date.today().isoformat()
    parts: list[str] = [
        f"# Прогон {run_dir.name} — сводный документ\n",
        f"> Режим: `{_run_mode(run_dir)}`. Разделов: {len(md_files)}, "
        f"диаграмм: {len(png_files)}. Собрано: {stamp}.\n",
    ]
    for path in md_files:
        parts.append(_strip_mermaid(path.read_text(encoding="utf-8")).strip() + "\n")
    if png_files:
        parts.append(f"# Диаграммы — {run_dir.name}\n")
        for png in png_files:
            rel = png.relative_to(run_dir).as_posix()
            parts.append(f"## {png.stem}\n\n![{png.stem}]({rel})\n")
    return "\n\n".join(parts) + "\n", len(md_files), len(png_files)


def _which(*names: str) -> str | None:
    """Первая найденная в PATH команда из списка."""
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    """Запустить команду; при ошибке показать stderr и упасть."""
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise RuntimeError(f"команда завершилась с кодом {proc.returncode}: {cmd[0]}")


def _pandoc_html(md_path: Path, html_path: Path, run_dir: Path) -> None:
    """md -> самодостаточный HTML (картинки встроены как data URI)."""
    pandoc = _which("pandoc")
    if pandoc is None:
        raise RuntimeError("pandoc не найден в PATH")
    css_path = html_path.with_suffix(".css")
    css_path.write_text(CSS, encoding="utf-8")
    _run([
        pandoc, str(md_path), "-f", "gfm+smart", "-t", "html5",
        "--standalone", "--embed-resources", "--toc", "--toc-depth=2",
        f"--resource-path={run_dir}", "--css", str(css_path),
        "--metadata", f"pagetitle=Прогон {run_dir.name}", "--metadata", "lang=ru",
        "-o", str(html_path),
    ], cwd=run_dir)


def _chrome_pdf(chrome: str, html_path: Path, pdf_path: Path) -> None:
    """Напечатать локальный HTML в PDF через headless Chrome."""
    _run([
        chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--no-pdf-header-footer", "--virtual-time-budget=20000",
        f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri(),
    ])


def _xelatex_pdf(md_path: Path, pdf_path: Path) -> None:
    """Fallback-движок: pandoc + xelatex."""
    pandoc = _which("pandoc")
    if pandoc is None:
        raise RuntimeError("pandoc не найден в PATH")
    _run([
        pandoc, str(md_path), "-f", "gfm+smart", "-o", str(pdf_path),
        "--pdf-engine=xelatex", "-V", "mainfont=DejaVu Sans",
        "-V", "geometry:margin=2cm",
    ])


def export_pdf(run_dir: Path, out: Path | None = None, keep_html: bool = False) -> Path:
    """Собрать PDF прогона (md + png).

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        out: Путь к PDF; по умолчанию `<run_dir>/<run-id>.pdf`.
        keep_html: Сохранить ли `combined.html` рядом с PDF.

    Returns:
        Путь к созданному PDF.
    """
    run_dir = run_dir.resolve()
    if not run_dir.is_dir():
        raise SystemExit(f"ERROR: нет каталога прогона: {run_dir}")
    combined, n_md, n_png = build_combined_markdown(run_dir)
    pdf_path = (out or (run_dir / f"{run_dir.name}.pdf")).resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="itsf-pdf-") as tmp:
        tmpdir = Path(tmp)
        md_path = tmpdir / "combined.md"
        html_path = tmpdir / "combined.html"
        md_path.write_text(combined, encoding="utf-8")
        chrome = _which("google-chrome", "chromium", "chromium-browser", "chrome")
        if chrome is not None:
            _pandoc_html(md_path, html_path, run_dir)
            _chrome_pdf(chrome, html_path, pdf_path)
            engine = "chrome"
        else:
            _xelatex_pdf(md_path, pdf_path)
            engine = "xelatex"
        if keep_html and html_path.is_file():
            shutil.copy2(html_path, run_dir / f"{run_dir.name}.html")
    print(f"pdf: {pdf_path} ({n_md} разделов, {n_png} диаграмм, движок {engine})")
    return pdf_path


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="каталог прогона (output/<run-id>)")
    parser.add_argument("--out", type=Path, default=None, help="путь к PDF")
    parser.add_argument("--keep-html", action="store_true", help="сохранить combined.html")
    args = parser.parse_args(argv)
    export_pdf(args.run_dir, out=args.out, keep_html=args.keep_html)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Проверки генерации секции «Метрики eval» в README (METRICS-0.7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from render_metrics_readme import END, START, main, refresh_text, render_block

from summarize_eval import summarize


def _report(tmp_path: Path) -> Path:
    """Минимальный отчёт promptfoo: один пройденный кейс."""
    contract = {
        "id": "C1",
        "scenario": "S",
        "must_contain": ["A", "B"],
        "must_not_contain": ["X"],
    }
    results = [
        {
            "vars": {
                "id": "C1",
                "scenario": "S",
                "contract": json.dumps(contract, ensure_ascii=False),
            },
            "response": {"output": "A B"},
            "success": True,
        }
    ]
    path = tmp_path / "eval.json"
    path.write_text(
        json.dumps({"results": {"results": results}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def test_render_block_uses_real_numbers(tmp_path: Path) -> None:
    """Блок содержит реальные числа из сводки, а не плейсхолдеры."""
    block = render_block(summarize(_report(tmp_path)))
    assert "| Cases | 1 |" in block
    assert "| Hit rate (pass_rate) | 100.0% |" in block
    assert "| F1 | 100.0% |" in block


def test_refresh_text_replaces_between_markers() -> None:
    """Содержимое между маркерами заменяется, края сохраняются."""
    text = f"head\n{START}\nold\n{END}\ntail\n"
    updated = refresh_text(text, "new")
    assert f"{START}\nnew\n{END}" in updated
    assert "old" not in updated
    assert updated.startswith("head")
    assert updated.endswith("tail\n")


def test_refresh_text_requires_markers() -> None:
    """Без маркеров — ошибка, а не тихая вставка куда попало."""
    with pytest.raises(ValueError):
        refresh_text("no markers here", "x")


def test_main_check_then_write(tmp_path: Path) -> None:
    """--check ловит устаревший блок; запись делает его свежим."""
    report = _report(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text(f"# T\n{START}\nstale\n{END}\n", encoding="utf-8")
    assert main(["--report", str(report), "--readme", str(readme), "--check"]) == 1
    assert main(["--report", str(report), "--readme", str(readme)]) == 0
    assert main(["--report", str(report), "--readme", str(readme), "--check"]) == 0

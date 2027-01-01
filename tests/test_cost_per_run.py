"""Стоимость прогона по ролям (QUAL-0.3): токены, время, цена.

Зачем. Трейс уже пишет `prompt_eval_count`/`eval_count`, но прогон не отвечает
на вопрос «сколько это стоило». Эти тесты фиксируют агрегат по ролям из трейса,
тариф из конфига (нет тарифа — «нет данных», а не 0), сходимость суммы по ролям
с итогом и запись раздела в `run-report.md`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cost_per_run import (
    NO_DATA,
    PRICES_FILE,
    aggregate,
    detect_model,
    load_prices,
    load_trace,
    render_table,
    tariff_for,
    to_payload,
    total_of,
    upsert_section,
    write_run_report,
)

RECORDS = [
    {
        "ts": "2026-01-01T10:00:00+00:00",
        "call": "ORCH-01-chat",
        "model": "qwen3:8b",
        "prompt_eval_count": 100,
        "eval_count": 20,
    },
    {
        "ts": "2026-01-01T10:00:10+00:00",
        "call": "ORCH-02-chat",
        "model": "qwen3:8b",
        "prompt_eval_count": 200,
        "eval_count": 30,
    },
    {
        "ts": "2026-01-01T10:00:15+00:00",
        "call": "BA-01-foo",
        "model": "qwen3:8b",
        "prompt_eval_count": 300,
        "eval_count": 40,
    },
]


def test_aggregate_groups_by_role_and_matches_total() -> None:
    """Сумма по ролям сходится с итогом (токены, время, цена)."""
    tariff = (0.5, 1.0, False)
    rows = aggregate(RECORDS, tariff=tariff)
    total = total_of(RECORDS, tariff=tariff)
    assert {row.role for row in rows} == {"ORCH", "BA"}
    assert sum(r.calls for r in rows) == total.calls == 3
    assert sum(r.prompt_tokens for r in rows) == total.prompt_tokens == 600
    assert sum(r.eval_tokens for r in rows) == total.eval_tokens == 90
    assert sum(r.seconds for r in rows) == pytest.approx(total.seconds)
    assert sum(r.price_usd or 0.0 for r in rows) == pytest.approx(total.price_usd or 0.0)


def test_seconds_attribute_to_role_within_run() -> None:
    """Секунды — интервал до предыдущего вызова (без простоев между прогонами)."""
    rows = {row.role: row for row in aggregate(RECORDS)}
    assert rows["ORCH"].seconds == pytest.approx(10.0)
    assert rows["BA"].seconds == pytest.approx(5.0)
    assert total_of(RECORDS).seconds == pytest.approx(15.0)


def test_missing_tariff_renders_no_data() -> None:
    """Тарифа нет → «нет данных», а не 0."""
    rows = aggregate(RECORDS, tariff=None)
    total = total_of(RECORDS, tariff=None)
    assert all(row.price_usd is None for row in rows)
    table = render_table(rows, total)
    assert NO_DATA in table
    assert "0.0000" not in table


def test_local_tariff_zero_with_local_label() -> None:
    """Локальная модель — нулевой тариф с пометкой «локально»."""
    tariff = tariff_for("qwen3:8b", load_prices(PRICES_FILE))
    rows = aggregate(RECORDS, tariff=tariff)
    assert all(row.price_usd == 0.0 and row.local for row in rows)
    assert "локально" in render_table(rows)


def test_prices_file_marks_qwen_local() -> None:
    """Тарифы eval/prices.yaml: qwen3:8b локальный, неизвестной модели — None."""
    prices = load_prices(PRICES_FILE)
    entry = prices.get("qwen3:8b")
    assert entry is not None
    assert entry["local"] is True
    assert entry["price_per_1k_in"] == 0 and entry["price_per_1k_out"] == 0
    assert tariff_for("no-such-model", prices) is None


def test_detect_model_returns_single_model() -> None:
    """Модель трейса определяется, если она одна."""
    assert detect_model(RECORDS) == "qwen3:8b"
    assert detect_model([]) is None


def test_render_table_columns() -> None:
    """Таблица содержит токены, время и цену по ролям."""
    table = render_table(aggregate(RECORDS), total_of(RECORDS))
    assert "Токены (вход)" in table and "Токены (выход)" in table
    assert "Время, с" in table and "Цена, $" in table


def test_payload_has_roles_and_total() -> None:
    """JSON прогона: модель, роли, итог."""
    payload = to_payload(aggregate(RECORDS), total_of(RECORDS), model="qwen3:8b")
    assert payload["model"] == "qwen3:8b"
    assert len(payload["roles"]) == 2
    assert payload["total"]["calls"] == 3


def test_load_trace_skips_broken_lines(tmp_path: Path) -> None:
    """Битые строки JSONL пропускаются, пустые — тоже."""
    trace = tmp_path / "t.jsonl"
    trace.write_text('{"call": "ORCH-1"}\nnot-json\n\n', encoding="utf-8")
    assert load_trace(trace) == [{"call": "ORCH-1"}]


def test_upsert_section_replaces_existing() -> None:
    """Раздел стоимости заменяется, а не дублируется."""
    text = "# Report\n\n## Стоимость прогона по ролям\n\nold\n\n## Другое\nbody\n"
    updated = upsert_section(text, "Стоимость прогона по ролям", "new body")
    assert "old" not in updated
    assert "new body" in updated
    assert "## Другое" in updated


def test_write_run_report_creates_section(tmp_path: Path) -> None:
    """write_run_report создаёт run-report.md с разделом стоимости."""
    run = tmp_path / "run"
    run.mkdir()
    report = write_run_report(run, "| a |")
    assert report.is_file()
    assert "Стоимость прогона по ролям" in report.read_text(encoding="utf-8")

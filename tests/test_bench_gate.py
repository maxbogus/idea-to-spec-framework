"""Стенд замеров гейта (слой C): подачи A–E, отчёт, детектор расхождений.

Зачем. Замер подачи гейта (пять вариантов A–E) существовал ручными числами, а
разметка 34 пунктов (E2E-GATES-0.2) опиралась на эти абзацы. Здесь фиксируется,
что:

- подачи A–E объявлены в `prompts/gate-feeds.yaml` и рендерятся по настройкам:
  A — без заголовков/фактов/инструкции, B — разделитель, C — боевая подача
  (совпадает с умолчанием), D — выжимка (только таблицы), E — только
  семантические пункты;
- `run_bench` гоняет гейты по прогонам × гейтам × подачам, отчёт детерминирован
  (mock-транспорт) и совпадает со снимком `eval/golden/bench-gate.json`;
- `compare_to_reference` — детектор: ловит расхождение «ручные числа ↔
  воспроизводимый отчёт»;
- ложный провал считается по двум источникам (evidence против статуса и
  машинное расхождение «модель fail → код pass»).
"""

from __future__ import annotations

from idea_to_spec.bench_gate import (
    BenchRun,
    _false_failures,
    compare_to_reference,
    discover_runs,
    load_golden,
    report_to_dict,
    run_bench,
)
from idea_to_spec.gate_checklists import (
    GATE_FEEDS_YAML,
    feed_config,
    load_feed_configs,
    render_gate_submission,
)
from idea_to_spec.gate_runner import GateRunResult
from idea_to_spec.paths import EVAL_BENCH_GOLDEN_FILE, REPO_ROOT


def _args() -> dict[str, str]:
    """Два артефакта с прозой и markdown-таблицей."""
    return {
        "brief.md": "# Brief\n\nпроза брифа\n\n| поле | значение |\n|---|---|\n| цель | 80% |\n",
        "jtbd.md": "# JTBD\n\n| id | работа |\n|---|---|\n| J-1 | оформить |\n",
    }


def test_feeds_yaml_declares_five_variants() -> None:
    """Версионируемый YAML объявляет ровно подачи A–E."""
    assert (REPO_ROOT / GATE_FEEDS_YAML).is_file()
    feeds = load_feed_configs(REPO_ROOT)
    assert list(feeds) == ["A", "B", "C", "D", "E"]
    assert feed_config("C", REPO_ROOT).facts is True


def test_feed_a_glues_without_headers_facts_instruction() -> None:
    """Подача A: склейка без разделителей, фактов и инструкции."""
    submission = render_gate_submission("BA-gate", _args(), feed=feed_config("A"))
    assert "=== ФАЙЛ:" not in submission, "A — без заголовков файлов"
    assert "ФАКТЫ О ПРОГОНЕ" not in submission
    assert "ИНСТРУКЦИЯ" not in submission
    assert "проза брифа" in submission, "сырьё сохраняется (без выжимки)"


def test_feed_b_adds_separator_only() -> None:
    """Подача B: разделитель файлов есть, фактов и инструкции нет."""
    submission = render_gate_submission("BA-gate", _args(), feed=feed_config("B"))
    assert "=== ФАЙЛ: brief.md ===" in submission
    assert "ФАКТЫ О ПРОГОНЕ" not in submission
    assert "ИНСТРУКЦИЯ" not in submission


def test_feed_c_matches_default_submission() -> None:
    """Подача C из YAML — это прежнее поведение `render_gate_submission`."""
    explicit = render_gate_submission("BA-gate", _args(), feed=feed_config("C"))
    default = render_gate_submission("BA-gate", _args())
    assert explicit == default
    assert "ФАКТЫ О ПРОГОНЕ" in default
    assert "ИНСТРУКЦИЯ" in default


def test_feed_d_keeps_tables_and_drops_prose() -> None:
    """Подача D (выжимка): таблицы остаются, проза теряется."""
    submission = render_gate_submission("BA-gate", _args(), feed=feed_config("D"))
    assert "| цель | 80% |" in submission, "таблица должна остаться"
    assert "проза брифа" not in submission, "выжимка выбрасывает прозу"


def test_feed_e_sends_only_semantic_items() -> None:
    """Подача E: машинные пункты из чеклиста убираются, семантические — нет."""
    submission = render_gate_submission("BA-gate", _args(), feed=feed_config("E"))
    assert "BA-01" in submission, "семантический пункт остаётся"
    assert "BA-04" not in submission, "машинный пункт (код) модели не нужен"


def test_report_is_deterministic() -> None:
    """Повторный прогон того же набора даёт тот же отчёт (mock-транспорт)."""
    runs = discover_runs(REPO_ROOT / "output")[:2]
    first = report_to_dict(run_bench(runs, feed_ids=["C"]))
    second = report_to_dict(run_bench(runs, feed_ids=["C"]))
    assert first == second
    assert first["schema_version"] == 1
    assert first["gates_total"] == len(runs) * 3


def test_mock_snapshot_matches_golden() -> None:
    """Воспроизводимый отчёт совпадает со снимком `eval/golden/bench-gate.json`."""
    runs = discover_runs(REPO_ROOT / "output")
    report = report_to_dict(run_bench(runs))
    problems = compare_to_reference(report, load_golden()["mock_snapshot"])
    assert problems == [], "стенд разошёлся со снимком: " + "; ".join(problems)


def test_feed_e_contract_never_holds() -> None:
    """Подача E нежизнеспособна: без машинных пунктов контракт не соблюсти."""
    runs = discover_runs(REPO_ROOT / "output")[:1]
    report = run_bench(runs, feed_ids=["E"])
    assert report.feeds["E"].contract_ok == 0


def test_detector_flags_manual_vs_report_divergence() -> None:
    """Детектор ловит искажённое число «ручные vs воспроизводимый»."""
    reference = {
        "feeds": {
            "A": {"contract_ok": 13, "first_attempt": None, "false_failures": 12},
            "C": {"contract_ok": 20, "first_attempt": 14, "false_failures": 9},
        }
    }
    report = {
        "feeds": {
            "A": {"contract_ok": 13, "first_attempt": 0, "false_failures": 12},
            "C": {"contract_ok": 20, "first_attempt": 14, "false_failures": 9},
        }
    }
    assert compare_to_reference(report, reference) == [], "равные числа — не расхождение"

    report["feeds"]["C"]["contract_ok"] = 19
    problems = compare_to_reference(report, reference)
    assert any("C.contract_ok" in problem and "19" in problem for problem in problems)


def test_detector_reports_missing_feed() -> None:
    """Подачи из эталона нет в отчёте — это расхождение, а не тишина."""
    reference = {"feeds": {"A": {"contract_ok": 13, "first_attempt": None, "false_failures": 12}}}
    problems = compare_to_reference({"feeds": {}}, reference)
    assert any("A:" in problem for problem in problems)


def test_false_failures_counts_evidence_contradiction() -> None:
    """fail с evidence-подтверждением — ложный провал."""
    payload = {
        "checks": [
            {"id": "BA-01", "status": "fail", "evidence": "в brief.md строка подтверждает пункт"}
        ]
    }
    result = GateRunResult(
        gate="BA-gate",
        payload=payload,
        problems=[],
        overrides=[],
        attempts=1,
        raw_responses=[],
    )
    assert _false_failures(result) == 1


def test_false_failures_counts_machine_override_to_pass() -> None:
    """Ложный провал, снятый кодом (модель fail → код pass), тоже считается."""
    result = GateRunResult(
        gate="BA-gate",
        payload={"checks": []},
        problems=[],
        overrides=["BA-04: модель fail → код pass"],
        attempts=1,
        raw_responses=[],
    )
    assert _false_failures(result) == 1


def test_discover_runs_returns_sorted_reference_runs() -> None:
    """`discover_runs` берёт каталоги с `validation-report.md` в порядке имён."""
    runs = discover_runs(REPO_ROOT / "output")
    names = [run.name for run in runs]
    assert names == sorted(names)
    assert "auto-005" in names
    assert all(isinstance(run, BenchRun) for run in runs)


def test_golden_file_has_manual_reference_and_snapshot() -> None:
    """Golden стенда содержит ручные числа и снимок mock-отчёта."""
    assert EVAL_BENCH_GOLDEN_FILE.is_file()
    golden = load_golden()
    assert golden["manual_reference"]["gates_total"] == 21
    assert set(golden["manual_reference"]["feeds"]) == {"A", "B", "C", "D", "E"}
    assert "mock_snapshot" in golden

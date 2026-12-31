"""Hallucination-rate и evidence-coverage eval-выходов (ATOM-5.2).

Golden-набор (`eval/golden/quality.json`) фиксирует метки находок
evidence/hallucinated; `summarize_eval` отдаёт метрики в сводке и в `--json`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

from idea_to_spec.eval_quality import (
    extract_findings,
    has_evidence,
    is_hallucinated,
    quality_metrics,
)
from idea_to_spec.paths import EVAL_QUALITY_GOLDEN_FILE
from summarize_eval import summarize

REPO_ROOT = Path(__file__).resolve().parent.parent


def _golden() -> dict[str, Any]:
    """Прочитать golden-набор метрик качества."""
    return cast(dict[str, Any], json.loads(EVAL_QUALITY_GOLDEN_FILE.read_text(encoding="utf-8")))


def _output_with_findings(findings: list[dict[str, Any]]) -> str:
    """Ответ fact-check с массивом outputs.findings."""
    return json.dumps(
        {"name": "fact-check", "outputs": {"findings": findings}},
        ensure_ascii=False,
    )


def _report(tmp_path: Path, output: str) -> Path:
    """Минимальный отчёт promptfoo с одним кейсом fact-check."""
    contract = {
        "id": "FC-GOLD",
        "scenario": "FC",
        "role": "fact-check",
        "mode": "auto",
        "must_contain": [],
        "must_not_contain": [],
    }
    item = {
        "vars": {
            "id": contract["id"],
            "scenario": contract["scenario"],
            "contract": json.dumps(contract, ensure_ascii=False),
        },
        "response": {"output": output},
        "success": True,
    }
    path = tmp_path / "eval.json"
    path.write_text(
        json.dumps({"results": {"results": [item]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def test_golden_labels_match_metrics() -> None:
    """Golden-набор: метки находок и агрегат сходятся."""
    golden = _golden()
    items = golden["items"]
    for item in items:
        finding = item["finding"]
        assert has_evidence(finding) is item["evidence"], item["id"]
        assert is_hallucinated(finding) is item["hallucinated"], item["id"]
    assert quality_metrics([item["finding"] for item in items]) == golden["expected"]


def test_extract_findings_from_fact_check_outputs() -> None:
    """Находки fact-check лежат в outputs.findings."""
    output = _output_with_findings(
        [{"claim": "X", "status": "требует проверки", "source": "", "reason": "нет источника"}]
    )
    findings = extract_findings(output)
    assert len(findings) == 1
    assert findings[0]["claim"] == "X"


def test_extract_findings_from_critic_top_level() -> None:
    """Находки критика лежат в findings верхнего уровня."""
    output = json.dumps(
        {"findings": [{"where": "FR-1", "status": "противоречие", "why": "…"}], "verdict": {}},
        ensure_ascii=False,
    )
    findings = extract_findings(output)
    assert findings[0]["where"] == "FR-1"


def test_extract_findings_handles_markdown_fence() -> None:
    """JSON в ```json-обёртке тоже разбирается."""
    payload = _output_with_findings([{"claim": "X", "status": "требует проверки", "reason": "r"}])
    assert len(extract_findings("```json\n" + payload + "\n```")) == 1


def test_extract_findings_without_json_is_empty() -> None:
    """Ответ без JSON — пустой список находок, а не ошибка."""
    assert extract_findings("просто текст без JSON") == []


def test_quality_metrics_empty_is_zero() -> None:
    """Пустой набор находок даёт нулевые метрики."""
    assert quality_metrics([]) == {
        "findings": 0,
        "with_evidence": 0,
        "hallucinated": 0,
        "evidence_coverage": 0.0,
        "hallucination_rate": 0.0,
    }


def test_summarize_reports_quality_metrics(tmp_path: Path) -> None:
    """summarize_eval считает hallucination_rate и evidence_coverage."""
    output = _output_with_findings(
        [
            {"claim": "A", "status": "подтверждено", "source": "цитата", "reason": ""},
            {"claim": "B", "status": "подтверждено", "source": "", "reason": ""},
        ]
    )
    summary = summarize(_report(tmp_path, output))
    assert summary["hallucination_rate"] == 0.5
    assert summary["evidence_coverage"] == 0.5
    assert summary["finding_quality"]["findings"] == 2


def test_cli_json_includes_quality_metrics(tmp_path: Path) -> None:
    """`summarize_eval --json` отдаёт метрики качества находок."""
    output = _output_with_findings(
        [{"claim": "A", "status": "требует проверки", "source": "", "reason": "нет источника"}]
    )
    report = _report(tmp_path, output)
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "summarize_eval.py"), str(report), "--json"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    details = json.loads(completed.stdout)["details"]
    assert details["evidence_coverage"] == 1.0
    assert details["hallucination_rate"] == 0.0

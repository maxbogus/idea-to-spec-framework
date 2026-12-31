"""Confidence enum в находках fact-check/critic и в hallucination-log (ATOM-2.1).

Зачем. `finding.schema.json` донора различает уверенность находки:
`confirmed` (проверено), `suspected` (подозрение), `unknown` (данных нет).
Без этого «факт без источника» и «подозрение» выглядят одинаково. Проверка
детерминированная: enum объявлен в промптах субагентов, колонка есть в
шаблоне журнала, а writer переносит значение в артефакт.
"""

from __future__ import annotations

from pathlib import Path

from idea_to_spec.artifact_writer import _write_hallucination_log
from idea_to_spec.paths import REPO_ROOT, SUBAGENTS_DIR

FACT_CHECK = SUBAGENTS_DIR / "fact-check.md"
CRITIC = SUBAGENTS_DIR / "requirements-critic.md"
TEMPLATE = REPO_ROOT / "templates" / "hallucination-log.md"
ENUM = ("confirmed", "suspected", "unknown")


def test_fact_check_prompt_declares_confidence_enum() -> None:
    """fact-check объявляет поле confidence и все три значения enum."""
    text = FACT_CHECK.read_text(encoding="utf-8")
    assert "confidence" in text
    for value in ENUM:
        assert value in text, f"fact-check: нет значения confidence {value}"


def test_critic_prompt_declares_confidence_enum() -> None:
    """critic объявляет поле confidence и все три значения enum."""
    text = CRITIC.read_text(encoding="utf-8")
    assert "confidence" in text
    for value in ENUM:
        assert value in text, f"critic: нет значения confidence {value}"


def test_hallucination_log_template_has_confidence_column() -> None:
    """Шаблон журнала содержит колонку «Достоверность» и пояснение enum."""
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "Достоверность" in text
    for value in ENUM:
        assert value in text, f"шаблон журнала: нет значения {value}"


def test_writer_renders_confidence_column(tmp_path: Path) -> None:
    """Writer переносит confidence находки fact-check в колонку журнала."""
    answers = {
        "fact-check": {
            "prompt_hash": "x",
            "outputs": {
                "findings": [
                    {
                        "claim": "Отклик 300 мс",
                        "artifact": "NFR-1",
                        "status": "требует проверки",
                        "confidence": "suspected",
                        "source": "",
                        "reason": "Источник не задан",
                    }
                ]
            },
        }
    }
    written = _write_hallucination_log(tmp_path, answers, REPO_ROOT, overwrite=True)
    assert written == ["hallucination-log.md"]
    log = (tmp_path / "hallucination-log.md").read_text(encoding="utf-8")
    assert "Достоверность" in log
    assert "suspected" in log

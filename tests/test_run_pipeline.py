"""Цель `make run` и ночной прогон (L3-0.5).

Быстрые тесты проверяют проводку (цель Makefile, вход этапа, вызов
исполнителя) без модели; реальный вызов Ollama — в slow-тесте, без Ollama он
скипается.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import run_pipeline

from idea_to_spec import pipeline
from idea_to_spec.paths import REPO_ROOT


def test_make_run_target_is_wired() -> None:
    """`make run` вызывает run_pipeline.py с RUN и IDEA."""
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "run:" in makefile
    assert "run_pipeline.py --run" in makefile
    assert "--idea" in makefile


def test_build_input_includes_idea_and_existing_artifacts(tmp_path: Path) -> None:
    """Вход этапа: идея + уже записанные артефакты из `stage.input`."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "brief.md").write_text("Бриф-контент", encoding="utf-8")
    stage = pipeline.Stage(
        id="business",
        name="Business",
        role=("prompts/roles/product-manager.md",),
        input=("brief.md", "open-questions.md"),
        output=(),
        gate="BA-gate",
        return_to=("business",),
    )
    text = run_pipeline.build_input(stage, run_dir, "Идея продукта")
    assert "Идея продукта" in text
    assert "Бриф-контент" in text
    assert "open-questions.md" not in text


def test_main_wires_scaffold_and_contract_builder(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`main` разворачивает каркас и отдаёт исполнителю контракт по этапу."""
    recorded: dict[str, Any] = {}

    def fake_scaffold(run_id: str, out_root: Path) -> None:
        recorded["scaffold"] = (run_id, out_root)

    def fake_run_pipeline(run_dir: Path, contracts: Any, **kwargs: Any) -> Any:
        builder = kwargs["contract_builder"]
        stage = pipeline.Stage(
            id="business",
            name="Business",
            role=("prompts/roles/product-manager.md",),
            input=("brief.md",),
            output=(),
            gate="",
            return_to=(),
        )
        recorded["contract"] = builder(stage, "product-manager")
        recorded["report"] = kwargs.get("report")
        recorded["contracts"] = contracts
        return pipeline.PipelineRun(results=(), written=())

    monkeypatch.setattr(run_pipeline, "scaffold", fake_scaffold)
    monkeypatch.setattr(pipeline, "run_pipeline", fake_run_pipeline)
    code = run_pipeline.main(["--run", "demo-001", "--idea", "Идея", "--out-root", str(tmp_path)])
    assert code == 0
    assert capsys.readouterr().out
    assert recorded["scaffold"][0] == "demo-001"
    assert recorded["report"] is True
    assert recorded["contract"]["role"] == "product-manager"
    assert "Идея" in recorded["contract"]["input"]


def _ollama_ready(model: str) -> bool:
    """Доступны ли Ollama и нужная модель (для skip slow-теста)."""
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError):
        return False
    names = {str(item.get("name", "")) for item in payload.get("models", [])}
    return model in names


@pytest.mark.slow
def test_real_ollama_role_roundtrip() -> None:
    """Реальная модель проходит путь промпт → JSON → validate (нужна Ollama)."""
    model = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
    if not _ollama_ready(model):
        pytest.skip(f"Ollama или модель {model} недоступны — медленный тест пропущен")
    result = pipeline.run_role(
        {"role": "product-manager", "mode": "auto", "input": "Сервис заметок для студентов"},
        options=run_pipeline.options_for_model(model),
    )
    assert result.payload is not None, result.problems
    assert result.problems == []
    assert result.tokens_in > 0 or result.tokens_out > 0

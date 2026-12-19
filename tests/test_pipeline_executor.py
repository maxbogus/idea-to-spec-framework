"""Ядро исполнителя прогона (L3-0.2): transform_vars → validate → write_run.

Проверяется на фейковом транспорте модели — живой Ollama не нужен:

- промпт роли собирается через `transform_vars` и шаблон eval-конфига
  (тот же путь, что в eval);
- `validate_role_payload` отсекает битый ответ до записи в артефакты;
- запись идёт через `write_run` (тот же сборщик);
- порядок этапов берётся из `prompts/pipeline.yaml`, а не из кода;
- транспорт по умолчанию — `ollama_client.call_json`.
"""

from __future__ import annotations

import json
import types
from pathlib import Path
from typing import Any

import pytest

from idea_to_spec import ollama_client, pipeline
from idea_to_spec.paths import REPO_ROOT


def _mock_answers() -> dict[str, Any]:
    """Валидные ответы ролей из детерминированного replayer'а."""
    from test_e2e_pipeline import _mock_answers as answers

    return answers()


def _contract(role: str) -> dict[str, Any]:
    """Минимальный контракт роли для `transform_vars`."""
    return {"role": role, "mode": "auto", "input": "идея продукта"}


# --- сборка промпта ----------------------------------------------------------


def test_build_prompt_goes_through_transform_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    """Промпт собирается переменными `transform_vars`, а не своей копией."""
    seen: list[dict[str, Any]] = []

    def fake_transform(vars_block: dict[str, Any]) -> dict[str, Any]:
        seen.append(vars_block)
        return {
            "role": "product-manager",
            "mode": "auto",
            "role_prompt": "ROLE-PROMPT-TOKEN",
            "rules": "RULES-TOKEN",
            "input": "INPUT-TOKEN",
        }

    monkeypatch.setattr(pipeline, "transform_vars", fake_transform)
    prompt = pipeline.build_prompt(_contract("product-manager"))

    assert seen, "transform_vars не вызван"
    assert seen[0]["contract"]["role"] == "product-manager"
    assert "ROLE-PROMPT-TOKEN" in prompt
    assert "RULES-TOKEN" in prompt
    assert "INPUT-TOKEN" in prompt
    assert "{{role_prompt}}" not in prompt


def test_real_prompt_uses_eval_template() -> None:
    """Реальный промпт: шаблон eval-конфига + текст роли и общие правила."""
    prompt = pipeline.build_prompt(_contract("designer"))
    designer = (REPO_ROOT / "prompts" / "roles" / "designer.md").read_text(encoding="utf-8")
    assert "ПРОМПТ РОЛИ:" in prompt
    assert "ОБЩИЕ ПРАВИЛА" in prompt
    assert designer.strip()[:60] in prompt
    assert "{{" not in prompt


# --- проверка ответа до записи ----------------------------------------------


def test_invalid_payload_is_not_written(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Битый ответ (нет обязательных полей) до записи не доходит."""
    recorded: dict[str, Any] = {}

    def fake_write_run(
        run_dir: Path, answers: Any, root: Any = REPO_ROOT, *, overwrite: bool = False
    ) -> list[str]:
        recorded["answers"] = dict(answers)
        return []

    monkeypatch.setattr(pipeline, "write_run", fake_write_run)
    bad = json.dumps({"prompt_hash": "x"}, ensure_ascii=False)
    run = pipeline.run_pipeline(
        tmp_path / "run",
        {"product-manager": _contract("product-manager")},
        call_model=lambda prompt: bad,
    )
    assert run.results[0].problems, "validate_role_payload не увидел дефект"
    assert recorded["answers"] == {}


def test_valid_payload_written_via_write_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Валидный ответ пишется через `write_run` (тот же сборщик)."""
    pm = _mock_answers()["product-manager"]
    recorded: dict[str, Any] = {}

    def fake_write_run(
        run_dir: Path, answers: Any, root: Any = REPO_ROOT, *, overwrite: bool = False
    ) -> list[str]:
        recorded["answers"] = dict(answers)
        recorded["overwrite"] = overwrite
        return ["business-requirements.md"]

    monkeypatch.setattr(pipeline, "write_run", fake_write_run)
    run = pipeline.run_pipeline(
        tmp_path / "run",
        {"product-manager": _contract("product-manager")},
        call_model=lambda prompt: json.dumps(pm, ensure_ascii=False),
    )
    assert run.results[0].ok, run.results[0].problems
    assert recorded["answers"]["product-manager"] == pm
    assert recorded["overwrite"] is True
    assert run.written == ("business-requirements.md",)


# --- порядок этапов из YAML --------------------------------------------------


def test_pipeline_order_comes_from_pipeline_yaml(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Исполнитель идёт по этапам `pipeline.yaml`, а не по порядку контрактов."""
    stages = (
        pipeline.Stage(
            id="second",
            name="Second",
            role=("prompts/roles/architect.md",),
            input=(),
            output=(),
            gate="",
            return_to=(),
        ),
        pipeline.Stage(
            id="first",
            name="First",
            role=("prompts/roles/designer.md",),
            input=(),
            output=(),
            gate="",
            return_to=(),
        ),
    )
    monkeypatch.setattr(pipeline, "load_pipeline", lambda root=None: stages)
    monkeypatch.setattr(
        pipeline, "write_run", lambda run_dir, answers, root=REPO_ROOT, *, overwrite=False: []
    )
    calls: list[str] = []

    def fake_run_role(contract: Any, call_model: Any = None, **kwargs: Any) -> Any:
        calls.append(str(contract["role"]))
        return pipeline.RoleResult(
            role=str(contract["role"]), payload=None, problems=["stop"], attempts=1
        )

    monkeypatch.setattr(pipeline, "run_role", fake_run_role)
    contracts = {
        "designer": _contract("designer"),
        "architect": _contract("architect"),
    }
    pipeline.run_pipeline(tmp_path / "run", contracts, call_model=lambda prompt: "{}")
    assert calls == ["architect", "designer"]


# --- транспорт по умолчанию --------------------------------------------------


def test_default_transport_uses_ollama_call_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Без инъекции ответ берётся через `ollama_client.call_json`."""
    pm = _mock_answers()["product-manager"]
    text = json.dumps(pm, ensure_ascii=False)
    seen: dict[str, Any] = {}

    def fake_call_json(
        prompt: str, options: Any, name: str = "call"
    ) -> tuple[dict[str, Any] | None, Any]:
        seen["name"] = name
        seen["prompt"] = prompt
        return json.loads(text), types.SimpleNamespace(text=text)

    monkeypatch.setattr(ollama_client, "call_json", fake_call_json)
    result = pipeline.run_role(_contract("product-manager"))
    assert result.ok, result.problems
    assert seen["name"] == "product-manager"
    assert "ПРОМПТ РОЛИ:" in seen["prompt"]

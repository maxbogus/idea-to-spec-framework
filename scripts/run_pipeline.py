"""Полный прогон конвейера одной командой: `make run RUN=<id> IDEA="..."`.

Зачем. `idea_to_spec.pipeline` умеет этапы, гейты и отчёт, но точки входа для
целого прогона не было: шаги делал агент вручную. Скрипт разворачивает каркас
прогона, исполняет этапы `prompts/pipeline.yaml` с локальной моделью (Ollama)
и пишет метрики/журналы в `run-report.md`.

Запуск:
    uv run python scripts/run_pipeline.py --run auto-006 --idea "..." [--model qwen3:8b]
или:
    make run RUN=auto-006 IDEA="..."

Границы: прогон ~40 мин — ночная цель, не часть `make check`; slow-тест
помечен `@pytest.mark.slow` и скипается без Ollama.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

#: Скрипт запускается из `scripts/`, пакет `idea_to_spec` лежит рядом.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from idea_to_spec import ollama_client, openai_client, pipeline  # noqa: E402
from idea_to_spec.paths import REPO_ROOT  # noqa: E402

#: Модель по умолчанию — та, на которой проходит основной прогон.
DEFAULT_MODEL = "qwen3:8b"


def options_for_model(model: str) -> dict[str, Any]:
    """Конфиг Ollama как в eval: то же окно, без «размышлений», JSON-режим."""
    return {
        "config": {
            "model": model,
            "temperature": 0,
            "num_predict": 3500,
            "top_p": 1,
            "num_ctx": 16384,
            "think": False,
            "json_mode": True,
        }
    }


def scaffold(run_id: str, out_root: Path) -> None:
    """Развернуть каркас прогона (`scaffold-run.sh <run> full "" <out-root>`)."""
    script = REPO_ROOT / "scripts" / "scaffold-run.sh"
    completed = subprocess.run(
        ["bash", str(script), run_id, "full", "", str(out_root)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"scaffold не отработал: {completed.stderr.strip()}")


def build_input(stage: pipeline.Stage, run_dir: Path, idea: str) -> str:
    """Вход роли этапа: идея + уже записанные артефакты из `stage.input`."""
    parts = [f"ИДЕЯ:\n{idea}"]
    for name in stage.input:
        path = run_dir / name
        if path.is_file():
            parts.append(f"=== ФАЙЛ: {name} ===\n{path.read_text(encoding='utf-8')}")
    return "\n\n".join(parts)


def _backend() -> Any:
    """Выбрать бэкенд по `ITSF_BACKEND` (по умолчанию Ollama).

    `ITSF_BACKEND=openai` переключает на OpenAI-совместимый
    `/v1/chat/completions` — llama.cpp `llama-server` (локально) или
    PlusVibe/DeepSeek (облако). Тем самым llama-server подключается без
    нового транспорта.
    """
    return openai_client if os.environ.get("ITSF_BACKEND", "ollama") == "openai" else ollama_client


def _role_transport(options: dict[str, Any]) -> pipeline.ReplyModel:
    """Транспорт роли через выбранный бэкенд (токены и тег модели)."""
    client = _backend()

    def call(prompt: str) -> pipeline.ModelReply:
        _payload, reply = client.call_json(prompt, options, name="run-role")
        return pipeline.ModelReply(
            text=reply.text,
            model=reply.model,
            tokens_in=reply.prompt_eval_count,
            tokens_out=reply.eval_count,
        )

    return call


def _gate_transport(options: dict[str, Any]) -> pipeline.CallModel:
    """Транспорт гейта через выбранный бэкенд."""
    client = _backend()

    def call(prompt: str) -> str:
        _payload, reply = client.call_json(prompt, options, name="run-gate")
        return str(reply.text)

    return call


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI `make run`.

    Args:
        argv: Аргументы командной строки.

    Returns:
        0 — прогон выполнен; 2 — неверные аргументы (argparse).
    """
    parser = argparse.ArgumentParser(description="Полный прогон конвейера (Ollama)")
    parser.add_argument("--run", required=True, help="id прогона (auto-006)")
    parser.add_argument("--idea", required=True, help="сырая идея as-is")
    parser.add_argument("--out-root", default="output", help="каталог прогонов")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="тег модели Ollama")
    parser.add_argument("--no-gates", action="store_true", help="не вызывать гейты")
    args = parser.parse_args(argv)

    out_root = Path(args.out_root)
    if not out_root.is_absolute():
        out_root = REPO_ROOT / out_root
    run_dir = out_root / args.run
    scaffold(args.run, out_root)

    options = options_for_model(args.model)
    idea = str(args.idea)

    def contract_for(stage: pipeline.Stage, role: str) -> dict[str, Any] | None:
        return {"role": role, "mode": "auto", "input": build_input(stage, run_dir, idea)}

    run = pipeline.run_pipeline(
        run_dir,
        {},
        call_model=_role_transport(options),
        gate_model=None if args.no_gates else _gate_transport(options),
        report=True,
        contract_builder=contract_for,
    )
    ok_roles = sum(1 for result in run.results if result.ok)
    passed_gates = sum(1 for attempt in run.journal if attempt.status == "passed")
    print(
        f"run: {args.run} — ролей {ok_roles}/{len(run.results)}, "
        f"гейтов passed {passed_gates}/{len(run.journal)}, файлов {len(run.written)}"
    )
    diagrams = [name for name in run.written if name.endswith((".mmd", ".bpmn"))]
    print(f"run: диаграмм {len(diagrams)}")
    print(f"run: отчёт {run_dir / 'run-report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

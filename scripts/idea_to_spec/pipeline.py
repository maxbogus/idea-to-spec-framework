"""Конвейер прогона: загрузка `prompts/pipeline.yaml`, рендер Шага 3, проверка.

Зачем модуль. Порядок этапов жил только прозой в `prompts/start.md` (Шаг 3):
оркестратор решал его сам, и пропущенный этап замечал только человек.
Теперь этапы — машиночитаемый `prompts/pipeline.yaml`, а таблица Шага 3 —
производная от него (как `prompts/gate-checklists.md` из YAML).

Здесь:

- `load_pipeline` — чтение этапов: id, имя, роль, вход, выход, гейт после,
  `return_to`;
- `render_section` — таблица «Шаг 3. Конвейер» из YAML;
- `check_section` — проверка, что таблица в `prompts/start.md` — производная от
  `prompts/pipeline.yaml` и каждый этап YAML в ней описан;
- `replace_section` — замена тела блока между маркерами `pipeline:start` /
  `pipeline:end` в `prompts/start.md`.

Ядро исполнителя прогона (L3-0.2):

- `build_prompt` — промпт роли тем же путём, что в eval: `transform_vars`
  (переменные) + шаблон `role-turn` из `eval/promptfooconfig.yaml`;
- `run_role` — вызов модели (`ollama_client.call_json`), проверка ответа
  `validate_role_payload` до записи, один ремонтный повтор;
- `run_pipeline` — этапы в порядке `prompts/pipeline.yaml`: роль → промпт →
  ответ → проверка → запись через `write_run`.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from idea_to_spec import ollama_client, openai_client
from idea_to_spec.artifact_writer import write_run
from idea_to_spec.diagram_builder import build_diagrams
from idea_to_spec.gate_runner import run_gate
from idea_to_spec.ollama_client import REPAIR_SUFFIX, extract_json_object
from idea_to_spec.paths import REPO_ROOT
from idea_to_spec.role_schemas import validate_role_payload
from idea_to_spec.sanitize import sanitize_payload
from promptfoo_transform import transform_vars

#: YAML-источник конвейера и производный раздел.
PIPELINE_YAML = Path("prompts") / "pipeline.yaml"
START_MD = Path("prompts") / "start.md"

#: Маркеры блока Шага 3 в `prompts/start.md`, который рендерится из YAML.
START_MARKER = "<!-- pipeline:start -->"
END_MARKER = "<!-- pipeline:end -->"

#: Суффиксы, которые рендерер оформляет как код (имя файла/путь).
_ARTIFACT_SUFFIXES = (".md", ".json", ".jsonl", ".mmd", ".bpmn", ".yaml", ".sh", ".py")


@dataclass(frozen=True)
class Stage:
    """Этап конвейера прогона.

    Attributes:
        id: Значение enum `stage` оркестратора (`business`).
        name: Человеческое имя этапа (`Business`).
        role: Промпт(ы), исполняющие этап.
        input: Вход этапа (артефакты прошлых этапов или бриф).
        output: Артефакты, которые этап пишет в `output/<run-id>/`.
        gate: Гейт после этапа (пусто — гейта нет).
        return_to: Этапы возврата доработки при провале гейта.
    """

    id: str
    name: str
    role: tuple[str, ...]
    input: tuple[str, ...]
    output: tuple[str, ...]
    gate: str
    return_to: tuple[str, ...]


def _as_tuple(value: object) -> tuple[str, ...]:
    """Привести значение YAML к кортежу строк.

    Args:
        value: Список, строка или None.

    Returns:
        Кортеж строк (пустой для None).
    """
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list):
        return tuple(str(line) for line in value)
    return ()


def load_pipeline(root: Path | None = None) -> tuple[Stage, ...]:
    """Загрузить этапы из `prompts/pipeline.yaml`.

    Args:
        root: Корень репозитория.

    Returns:
        Этапы в порядке объявления.

    Raises:
        ValueError: Если запись этапа нарушена (нет id / это не объект).
    """
    base = root or REPO_ROOT
    path = base / PIPELINE_YAML
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("stages"), list):
        return ()
    stages: list[Stage] = []
    for index, raw_stage in enumerate(cast(list[Any], data["stages"])):
        if not isinstance(raw_stage, dict):
            raise ValueError(f"{PIPELINE_YAML.as_posix()}: stages[{index}] — не объект")
        stage = cast(dict[str, Any], raw_stage)
        stage_id = str(stage.get("id", "")).strip()
        if not stage_id:
            raise ValueError(f"{PIPELINE_YAML.as_posix()}: у stages[{index}] нет id")
        stages.append(
            Stage(
                id=stage_id,
                name=str(stage.get("name") or stage_id),
                role=_as_tuple(stage.get("role")),
                input=_as_tuple(stage.get("input")),
                output=_as_tuple(stage.get("output")),
                gate=str(stage.get("gate") or ""),
                return_to=_as_tuple(stage.get("return_to")),
            )
        )
    return tuple(stages)


def _fmt(items: tuple[str, ...], *, code: bool = False) -> str:
    """Отформатировать список значений для ячейки таблицы.

    Args:
        items: Значения (роль, вход, выход, return_to).
        code: Всегда оформлять как код (для идентификаторов этапов).

    Returns:
        Строка ячейки; пустой список — прочерк.
    """
    if not items:
        return "—"
    rendered: list[str] = []
    for item in items:
        if code or item.endswith(_ARTIFACT_SUFFIXES):
            rendered.append(f"`{item}`")
        else:
            rendered.append(item)
    return ", ".join(rendered)


def _gate_cell(stage: Stage) -> str:
    """Ячейка «Гейт после»: имя гейта жирным или прочерк."""
    return f"**{stage.gate}**" if stage.gate else "—"


def render_section(root: Path | None = None) -> str:
    """Собрать таблицу «Шаг 3. Конвейер» из `prompts/pipeline.yaml`.

    Args:
        root: Корень репозитория.

    Returns:
        Markdown-таблица этапов (тело блока между маркерами).
    """
    lines: list[str] = [
        "| Этап | Роль + промпт | Вход | Выход | Гейт после | Возврат |",
        "|---|---|---|---|---|---|",
    ]
    for stage in load_pipeline(root):
        lines.append(
            f"| {stage.name} | {_fmt(stage.role)} | {_fmt(stage.input)} | "
            f"{_fmt(stage.output)} | {_gate_cell(stage)} | "
            f"{_fmt(stage.return_to, code=True)} |"
        )
    return "\n".join(lines)


def _extract_block(text: str) -> str | None:
    """Вернуть тело блока между маркерами `pipeline:start` / `pipeline:end`.

    Args:
        text: Содержимое `prompts/start.md`.

    Returns:
        Текст блока или None, если маркеров нет или они в неверном порядке.
    """
    start = text.find(START_MARKER)
    end = text.find(END_MARKER)
    if start == -1 or end == -1 or end < start:
        return None
    return text[start + len(START_MARKER) : end].strip("\n")


def replace_section(text: str, body: str) -> str:
    """Заменить тело блока Шага 3 между маркерами на `body`.

    Args:
        text: Содержимое `prompts/start.md`.
        body: Новое тело блока (таблица из `render_section`).

    Returns:
        Обновлённый текст `prompts/start.md`.

    Raises:
        ValueError: Если маркеры не найдены.
    """
    start = text.find(START_MARKER)
    end = text.find(END_MARKER)
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"prompts/start.md: нет маркеров {START_MARKER!r} / {END_MARKER!r}")
    before = text[: start + len(START_MARKER)]
    after = text[end:]
    return f"{before}\n{body}\n{after}"


def check_section(root: Path | None = None) -> list[str]:
    """Проверить, что Шаг 3 в `prompts/start.md` — производная `pipeline.yaml`.

    Args:
        root: Корень репозитория.

    Returns:
        Список проблем (пустой — раздел актуален и описывает все этапы).
    """
    base = root or REPO_ROOT
    start_path = base / START_MD
    if not start_path.is_file():
        return [f"{START_MD.as_posix()}: файл не найден"]
    text = start_path.read_text(encoding="utf-8")
    block = _extract_block(text)
    if block is None:
        return [f"{START_MD.as_posix()}: не найдены маркеры {START_MARKER} / {END_MARKER}"]
    stages = load_pipeline(base)
    if block.strip() == render_section(base).strip():
        return []
    missing = [stage.name for stage in stages if stage.name not in block]
    if missing:
        return [
            f"{START_MD.as_posix()}: этапы из pipeline.yaml не описаны в Шаге 3: "
            + ", ".join(missing)
        ]
    return [f"{START_MD.as_posix()}: раздел Шаг 3 устарел (запусти `make pipeline-index`)"]


#: Eval-конфиг с шаблоном промпта роли (источник правды для сборки).
EVAL_CONFIG = Path("eval") / "promptfooconfig.yaml"
#: id промпта в eval-конфиге.
ROLE_PROMPT_ID = "role-turn"

#: Путь промпта роли → id роли, который ждёт `transform_vars`.
_ROLE_ID_BY_PATH = {
    "prompts/orchestrator.md": "orchestrator",
    "subagents/fact-check.md": "fact-check",
    "subagents/requirements-critic.md": "critic",
}

#: Транспорт модели: промпт → сырой текст ответа.
CallModel = Callable[[str], str]


@dataclass(frozen=True)
class ModelReply:
    """Ответ модели с метаданными для журнала стадий.

    Attributes:
        text: Текст ответа (сырой).
        model: Тег модели (`qwen3:8b`).
        tokens_in: Токены промпта (`prompt_eval_count`).
        tokens_out: Токены ответа (`eval_count`).
    """

    text: str
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0


#: Транспорт с метаданными: промпт → ответ с токенами и моделью.
ReplyModel = Callable[[str], ModelReply]

#: Любой транспорт роли: строка текста или ответ с метаданными.
Transport = CallModel | ReplyModel

#: Построитель контракта этапа: `(этап, роль) -> контракт | None`. Нужен,
#: когда вход роли зависит от уже записанных артефактов прогона (`make run`).
ContractBuilder = Callable[[Stage, str], Mapping[str, Any] | None]

_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")


@dataclass(frozen=True)
class RoleResult:
    """Итог вызова одной роли прогона.

    Attributes:
        role: Id роли (`product-manager`).
        payload: Разобранный ответ (или None, если JSON не получен).
        problems: Проблемы контракта (пусто — ответ соответствует схеме).
        attempts: Сколько вызовов модели сделано (1 — без ремонта).
        model: Тег модели, ответившей на роль.
        tokens_in: Токены промпта (сумма по попыткам).
        tokens_out: Токены ответа (сумма по попыткам).
        seconds: Длительность вызовов роли, секунды.
    """

    role: str
    payload: dict[str, Any] | None
    problems: list[str]
    attempts: int
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        """Ответ валиден и может идти в артефакты."""
        return self.payload is not None and not self.problems


@dataclass(frozen=True)
class GateAttempt:
    """Одна попытка гейта в цикле возврата на доработку (журнал прогона).

    Attributes:
        gate: Имя гейта (`BA-gate`).
        attempt: Номер попытки в цикле (1 .. `max_gate_attempts`).
        status: `passed`, `failed` или `invalid` (контракт гейта нарушен).
        missing: Проваленные пункты (id) из вердикта.
        return_to: Этап возврата доработки (пусто при `passed`).
    """

    gate: str
    attempt: int
    status: str
    missing: tuple[str, ...]
    return_to: str


@dataclass(frozen=True)
class StageJournalEntry:
    """Строка журнала стадий: этап, роль, токены, секунды.

    Attributes:
        stage: Id этапа из `pipeline.yaml` (`business`).
        role: Id роли (`product-manager`).
        tokens_in: Токены промпта роли.
        tokens_out: Токены ответа роли.
        seconds: Длительность вызова роли, секунды.
    """

    stage: str
    role: str
    tokens_in: int
    tokens_out: int
    seconds: float


@dataclass(frozen=True)
class PipelineRun:
    """Итог прогона конвейера.

    Attributes:
        results: Итоги ролей в порядке выполнения.
        written: Файлы, записанные `write_run`.
        journal: Журнал попыток гейтов (каждая попытка — факт, не шум).
        stages: Журнал стадий: этап, роль, токены, секунды.
    """

    results: tuple[RoleResult, ...]
    written: tuple[str, ...]
    journal: tuple[GateAttempt, ...] = ()
    stages: tuple[StageJournalEntry, ...] = ()


def role_id_for(prompt_path: str) -> str:
    """Преобразовать путь промпта этапа (`pipeline.yaml`) в id роли.

    Args:
        prompt_path: Путь из поля `role` этапа (`prompts/roles/designer.md`).

    Returns:
        Id роли (`designer`), как его понимают `transform_vars` и `schemas.yaml`.
    """
    known = _ROLE_ID_BY_PATH.get(prompt_path)
    if known is not None:
        return known
    return Path(prompt_path).stem


def load_role_template(root: Path | None = None) -> str:
    """Вернуть шаблон промпта роли из eval-конфига (тот же, что в eval).

    Args:
        root: Корень репозитория.

    Returns:
        Текст шаблона `role-turn`.

    Raises:
        ValueError: В eval-конфиге нет шаблона `role-turn`.
    """
    base = root or REPO_ROOT
    data = yaml.safe_load((base / EVAL_CONFIG).read_text(encoding="utf-8"))
    prompts = data.get("prompts") if isinstance(data, dict) else None
    if isinstance(prompts, list):
        for raw in prompts:
            if isinstance(raw, dict) and raw.get("id") == ROLE_PROMPT_ID:
                template = raw.get("raw")
                if isinstance(template, str) and template:
                    return template
    raise ValueError(f"{EVAL_CONFIG.as_posix()}: нет промпта {ROLE_PROMPT_ID!r}")


def build_prompt(contract: Mapping[str, Any], root: Path | None = None) -> str:
    """Собрать промпт роли тем же путём, что в eval.

    Переменные промпта (`role_prompt`, `rules`, `input`, `mode`, `role`) даёт
    `transform_vars`; текст — шаблон `role-turn` из eval-конфига. Один источник
    правды на eval и на исполнителя: правка промпта видна обоим.

    Args:
        contract: Контракт роли (`role`, `mode`, `input`, ...).
        root: Корень репозитория.

    Returns:
        Готовый текст промпта.
    """
    vars_block = transform_vars({"contract": dict(contract)})
    template = load_role_template(root)
    return _PLACEHOLDER_RE.sub(
        lambda match: str(vars_block.get(match.group(1), match.group(0))),
        template,
    )


def _ollama_call(
    options: Mapping[str, Any] | None = None,
    name: str = "pipeline",
) -> ReplyModel:
    """Транспорт модели по умолчанию: Ollama или OpenAI-compat по `ITSF_BACKEND`.

    `ITSF_BACKEND=openai` переключает на OpenAI-совместимый `/v1/chat/completions`
    (llama.cpp `llama-server`, PlusVibe) — тем же клиентом, что и eval.

    Args:
        options: Опции провайдера (`config` с `num_ctx` / `num_predict` и т.д.).
        name: Имя вызова для трейса и сырого дампа.

    Returns:
        Функция `prompt -> ModelReply` (текст + токены + тег модели).
    """
    opts = dict(options or {})
    client = openai_client if os.environ.get("ITSF_BACKEND", "ollama") == "openai" else ollama_client

    def call(prompt: str) -> ModelReply:
        _payload, reply = client.call_json(prompt, opts, name=name)
        return ModelReply(
            text=reply.text,
            model=str(getattr(reply, "model", "") or ""),
            tokens_in=int(getattr(reply, "prompt_eval_count", 0) or 0),
            tokens_out=int(getattr(reply, "eval_count", 0) or 0),
        )

    return call


def run_role(
    contract: Mapping[str, Any],
    call_model: Transport | None = None,
    *,
    options: Mapping[str, Any] | None = None,
    root: Path | None = None,
    max_repairs: int = 1,
) -> RoleResult:
    """Вызвать роль и проверить ответ по схеме до записи в артефакты.

    Args:
        contract: Контракт роли (`role`, `mode`, `input`, ...).
        call_model: Транспорт модели (строка или `ModelReply`); инъекция для
            теста без живой модели, по умолчанию — `ollama_client.call_json`.
        options: Опции провайдера Ollama (прокидываются в `call_json`).
        root: Корень репозитория.
        max_repairs: Сколько ремонтных повторов при нарушении контракта.

    Returns:
        Итог роли: ответ, проблемы, попытки, токены и время.

    Raises:
        ValueError: В контракте нет поля `role`.
    """
    base = root or REPO_ROOT
    role = str(contract.get("role") or "")
    if not role:
        raise ValueError("контракт роли без поля role")
    call = call_model or _ollama_call(options, name=role)
    prompt = build_prompt(contract, base)

    payload: dict[str, Any] | None = None
    problems: list[str] = []
    attempts = 0
    model = ""
    tokens_in = 0
    tokens_out = 0
    seconds = 0.0
    for attempt in range(max_repairs + 1):
        attempts = attempt + 1
        current_prompt = prompt if attempt == 0 else prompt + REPAIR_SUFFIX
        started = time.monotonic()
        raw = call(current_prompt)
        seconds += time.monotonic() - started
        meta = raw if isinstance(raw, ModelReply) else ModelReply(text=raw)
        tokens_in += meta.tokens_in
        tokens_out += meta.tokens_out
        if meta.model:
            model = meta.model
        payload = extract_json_object(meta.text)
        if payload is None:
            problems = [f"{role}: ответ — не JSON-объект"]
            continue
        # Границы model-derived payload: control-chars и чрезмерные структуры
        # чистятся до проверки схемы и записи в артефакты (ATOM-1.2).
        payload = sanitize_payload(payload)
        problems = validate_role_payload(role, payload)
        if not problems:
            break
    return RoleResult(
        role=role,
        payload=payload,
        problems=problems,
        attempts=attempts,
        model=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        seconds=seconds,
    )


def _run_stage(
    stage: Stage,
    contracts: Mapping[str, Mapping[str, Any]],
    call_model: Transport | None,
    options: Mapping[str, Any] | None,
    base: Path,
    answers: dict[str, Any],
    results: list[RoleResult],
    stage_log: list[StageJournalEntry],
    contract_builder: ContractBuilder | None = None,
) -> bool:
    """Исполнить роли одного этапа; вернуть, выполнялся ли этап.

    Args:
        stage: Этап из `pipeline.yaml`.
        contracts: Контракты ролей по id роли.
        call_model: Транспорт модели.
        options: Опции провайдера Ollama.
        base: Корень репозитория.
        answers: Накопитель ответов ролей (мутируется).
        results: Накопитель итогов ролей (мутируется).
        stage_log: Накопитель журнала стадий (мутируется).
        contract_builder: Построитель контракта, если роли нет в `contracts`.

    Returns:
        True, если у этапа был хотя бы один контракт и роль вызвана.
    """
    ran = False
    for prompt_path in stage.role:
        role = role_id_for(prompt_path)
        contract = contracts.get(role)
        if contract is None and contract_builder is not None:
            contract = contract_builder(stage, role)
        if contract is None:
            continue
        result = run_role(contract, call_model, options=options, root=base)
        results.append(result)
        stage_log.append(
            StageJournalEntry(
                stage=stage.id,
                role=result.role,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                seconds=result.seconds,
            )
        )
        if result.ok and result.payload is not None:
            answers[role] = result.payload
        ran = True
    return ran


def _collect_artifacts(run_dir: Path) -> dict[str, str]:
    """Собрать markdown-артефакты прогона для подачи гейту.

    Args:
        run_dir: Каталог прогона.

    Returns:
        Отображение «имя файла → содержимое» (пусто, если файлов нет).
    """
    artifacts: dict[str, str] = {}
    if run_dir.is_dir():
        for path in sorted(run_dir.glob("*.md")):
            artifacts[path.name] = path.read_text(encoding="utf-8")
    return artifacts


def _machine_verdicts(run_dir: Path) -> dict[str, tuple[str, str]]:
    """Машинные вердикты пунктов гейта — кодом (`check_run`), не моделью.

    В эталонных прогонах машинные пункты (BA-04, BA-09, …) подтверждает
    `machine_gate_verdicts` из `scripts/check_run.py`; модель их не судит.
    Без этого `run_gate` отдаёт машинные пункты модели, и она валит
    подтверждённый кодом пункт (наблюдалось: BA-04 в auto-007).

    Args:
        run_dir: Каталог прогона.

    Returns:
        Отображение «id пункта → (status, reason)». Пусто, если каталога нет:
        считать машинные вердикты не по чему, и модель судит как прежде.
    """

    if not run_dir.is_dir():
        return {}
    from check_run import machine_gate_verdicts

    return machine_gate_verdicts(run_dir)


def _gate_attempt(
    gate_name: str,
    run_dir: Path,
    gate_model: CallModel,
    base: Path,
    attempt_no: int,
) -> GateAttempt:
    """Вызвать гейт и превратить вердикт в запись журнала.

    Args:
        gate_name: Имя гейта.
        run_dir: Каталог прогона (источник артефактов).
        gate_model: Транспорт модели гейта.
        base: Корень репозитория.
        attempt_no: Номер попытки в цикле.

    Returns:
        Запись журнала: статус, проваленные пункты, этап возврата.
    """
    outcome = run_gate(
        gate_name,
        _collect_artifacts(run_dir),
        gate_model,
        machine_verdicts=_machine_verdicts(run_dir),
        root=base,
    )
    payload = outcome.payload or {}
    raw_status = str(payload.get("status") or "")
    if raw_status == "passed" and outcome.ok:
        status = "passed"
    elif raw_status == "failed":
        status = "failed"
    else:
        status = "invalid"
    missing = tuple(str(item) for item in payload.get("missing") or ())
    return_to = str(payload.get("return_to") or "") if status == "failed" else ""
    return GateAttempt(
        gate=gate_name,
        attempt=attempt_no,
        status=status,
        missing=missing,
        return_to=return_to,
    )


def run_pipeline(
    run_dir: Path,
    contracts: Mapping[str, Mapping[str, Any]],
    call_model: Transport | None = None,
    *,
    options: Mapping[str, Any] | None = None,
    root: Path | None = None,
    gate_model: CallModel | None = None,
    max_gate_attempts: int = 2,
    report: bool = False,
    contract_builder: ContractBuilder | None = None,
) -> PipelineRun:
    """Исполнить этапы `pipeline.yaml`: роль → промпт → ответ → проверка → запись.

    Порядок этапов берётся из `prompts/pipeline.yaml`, а не из кода. В
    `write_run` попадают только ответы, прошедшие `validate_role_payload`:
    битый ответ не становится артефактом.

    Если передан `gate_model`, после этапа с гейтом вызывается
    `gate-reviewer` (чеклист — во входе через `render_gate_input`, не в
    промпте). Провал возвращает прогон на этап из `return_to`
    (`gate-checklists.yaml`), попыток не больше `max_gate_attempts`; каждая
    попытка пишется в журнал (`PipelineRun.journal`).

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        contracts: Контракты ролей по id роли (`product-manager` → контракт).
        call_model: Транспорт модели ролей (по умолчанию Ollama).
        options: Опции провайдера Ollama.
        root: Корень репозитория.
        gate_model: Транспорт модели гейта (None — гейты не вызываются).
        max_gate_attempts: Потолок попыток одного гейта в цикле возврата.
        report: Записать метрики и журналы в `run-report.md` (`write_run_report`).
        contract_builder: Построитель контракта этапа, если роли нет в `contracts`
            (вход роли строится из уже записанных артефактов — `make run`).

    Returns:
        Итоги ролей, записанные файлы, журнал попыток гейтов и журнал стадий.
    """
    base = root or REPO_ROOT
    stages = load_pipeline(base)
    stage_index = {stage.id: position for position, stage in enumerate(stages)}
    answers: dict[str, Any] = {}
    results: list[RoleResult] = []
    journal: list[GateAttempt] = []
    written: list[str] = []
    stage_log: list[StageJournalEntry] = []
    gate_attempts: dict[str, int] = {}
    index = 0
    while index < len(stages):
        stage = stages[index]
        ran = _run_stage(
            stage,
            contracts,
            call_model,
            options,
            base,
            answers,
            results,
            stage_log,
            contract_builder,
        )
        if ran:
            for name in write_run(run_dir, answers, base, overwrite=True):
                if name not in written:
                    written.append(name)
        next_index = index + 1
        if ran and gate_model is not None and stage.gate:
            attempt_no = gate_attempts.get(stage.gate, 0) + 1
            gate_attempts[stage.gate] = attempt_no
            attempt = _gate_attempt(stage.gate, run_dir, gate_model, base, attempt_no)
            journal.append(attempt)
            if attempt.status != "passed":
                if attempt_no >= max_gate_attempts:
                    break
                next_index = stage_index.get(attempt.return_to, index)
        index = next_index
    diagram_result = build_diagrams(run_dir)
    for name in diagram_result.built:
        if name not in written:
            written.append(name)
    run = PipelineRun(
        results=tuple(results),
        written=tuple(written),
        journal=tuple(journal),
        stages=tuple(stage_log),
    )
    if report:
        write_run_report(run_dir, run, root=base)
    return run


#: Заголовки таблицы «Метрики прогона» → каноническое имя метрики.
_METRIC_LABELS: dict[str, str] = {
    "model": "Модель",
    "prompt_version": "Версия промпта",
    "skills_used": "Скилы",
    "tokens_in": "Токены (вход)",
    "tokens_out": "Токены (выход)",
    "cost_usd": "Стоимость",
    "clarifications": "Уточнения",
    "duration_sec": "Длительность",
    "success": "Успех",
}

#: Путь промпта роли по её id (для производных метрик).
_ROLE_PROMPT_PATHS = {
    "orchestrator": "prompts/orchestrator.md",
    "fact-check": "subagents/fact-check.md",
    "critic": "subagents/requirements-critic.md",
}

_SKILL_RE = re.compile(r"skills/([a-z0-9-]+)/SKILL\.md")
_HEADING_RE = re.compile(r"^#{1,6}\s+(?P<title>.*)$")


def _normalize_label(text: str) -> str:
    """Нормализовать заголовок метрики: нижний регистр, один пробел."""
    return " ".join(text.strip().lower().split())


_LABEL_TO_METRIC: dict[str, str] = {
    _normalize_label(label): key for key, label in _METRIC_LABELS.items()
}


def _prompt_version(base: Path) -> str:
    """Версия промптов прогона — короткий SHA-256 реестра `prompt-hashes.json`."""
    path = base / "prompts" / "prompt-hashes.json"
    if not path.is_file():
        return "неизвестно"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _skills_used(roles: Sequence[str], base: Path) -> list[str]:
    """Скилы, на которые ссылаются промпты исполненных ролей."""
    names: set[str] = set()
    for role in roles:
        rel = _ROLE_PROMPT_PATHS.get(role, f"prompts/roles/{role}.md")
        path = base / rel
        if path.is_file():
            names.update(_SKILL_RE.findall(path.read_text(encoding="utf-8")))
    return sorted(names)


def _count_clarifications(run_dir: Path) -> int:
    """Число заполненных вопросов в `open-questions.md` прогона."""
    path = run_dir / "open-questions.md"
    if not path.is_file():
        return 0
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells or not re.fullmatch(r"Q-\d+", cells[0]):
            continue
        if any(cell for cell in cells[1:]):
            count += 1
    return count


def collect_metrics(
    run: PipelineRun,
    run_dir: Path,
    *,
    root: Path | None = None,
) -> dict[str, str]:
    """Собрать 9 обязательных метрик прогона (`session_analytics.REQUIRED_METRICS`).

    Числа производные: токены и модель — из ответов (`ModelReply`), версия
    промптов — хеш реестра, скилы — из промптов исполненных ролей, уточнения —
    из `open-questions.md`, длительность — измеренная сумма секунд, стоимость
    локальной модели — 0. Выдуманных значений нет (D018).
    """
    base = root or REPO_ROOT
    models = sorted({result.model for result in run.results if result.model})
    skills = _skills_used([result.role for result in run.results], base)
    success = all(result.ok for result in run.results) and all(
        attempt.status == "passed" for attempt in run.journal
    )
    return {
        "model": ", ".join(models) if models else "неизвестно",
        "prompt_version": _prompt_version(base),
        "skills_used": ", ".join(skills) if skills else "не использовались",
        "tokens_in": str(sum(result.tokens_in for result in run.results)),
        "tokens_out": str(sum(result.tokens_out for result in run.results)),
        "cost_usd": "0",
        "clarifications": str(_count_clarifications(run_dir)),
        "duration_sec": f"{sum(entry.seconds for entry in run.stages):.1f}",
        "success": "да" if success else "нет",
    }


def _fill_metrics(text: str, metrics: Mapping[str, str]) -> str:
    """Подставить значения метрик в таблицу раздела «Метрики прогона».

    Args:
        text: Текст `run-report.md`.
        metrics: Канонические метрики (`collect_metrics`).

    Returns:
        Текст с заполненной колонкой «Значение».
    """
    lines = text.splitlines()
    in_section = False
    for index, line in enumerate(lines):
        heading = _HEADING_RE.match(line.strip())
        if heading is not None:
            in_section = "метрики прогона" in heading.group("title").lower()
            continue
        if not in_section or not line.strip().startswith("|"):
            continue
        cells = line.strip().strip("|").split("|")
        if len(cells) < 2:
            continue
        key = _LABEL_TO_METRIC.get(_normalize_label(cells[0]))
        if key is None or key not in metrics:
            continue
        cells[1] = f" {metrics[key]} "
        lines[index] = "|" + "|".join(cells) + "|"
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def _upsert_section(text: str, title: str, body: str) -> str:
    """Заменить раздел `## <title>` или дописать его в конец отчёта.

    Args:
        text: Текст отчёта.
        title: Заголовок раздела без решёток (`Журнал стадий`).
        body: Тело раздела (markdown).

    Returns:
        Текст с обновлённым разделом.
    """
    heading = f"## {title}"
    lines = text.splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        if line.strip() == heading:
            start = index
            break
    if start is None:
        return text.rstrip() + f"\n\n{heading}\n\n{body}\n"
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if _HEADING_RE.match(lines[index].strip()) is not None:
            end = index
            break
    merged = [*lines[:start], heading, "", body, "", *lines[end:]]
    return "\n".join(merged).rstrip() + "\n"


def _render_stage_journal(entries: Sequence[StageJournalEntry]) -> str:
    """Таблица журнала стадий: этап, роль, токены, секунды."""
    lines = [
        "| Этап | Роль | Токены (вход) | Токены (выход) | Секунды |",
        "|---|---|---|---|---|",
    ]
    for entry in entries:
        lines.append(
            f"| {entry.stage} | {entry.role} | {entry.tokens_in} | "
            f"{entry.tokens_out} | {entry.seconds:.1f} |"
        )
    return "\n".join(lines)


def _render_iterations(journal: Sequence[GateAttempt]) -> str:
    """Таблица «Итерации и повторы»: попытки гейтов и возвраты."""
    if not journal:
        return "Повторов гейтов не было."
    lines = [
        "| Гейт | Попытка | Статус | Проваленные пункты | Куда возврат |",
        "|---|---|---|---|---|",
    ]
    for attempt in journal:
        missing = ", ".join(attempt.missing) or "—"
        return_to = attempt.return_to or "—"
        lines.append(
            f"| {attempt.gate} | {attempt.attempt} | {attempt.status} | {missing} | {return_to} |"
        )
    return "\n".join(lines)


def write_run_report(
    run_dir: Path,
    run: PipelineRun,
    *,
    root: Path | None = None,
) -> Path:
    """Заполнить `run-report.md`: метрики, журнал стадий, итерации и повторы.

    Args:
        run_dir: Каталог прогона (`output/<run-id>`).
        run: Итог `run_pipeline`.
        root: Корень репозитория.

    Returns:
        Путь к записанному `run-report.md`.
    """
    base = root or REPO_ROOT
    metrics = collect_metrics(run, run_dir, root=base)
    report = run_dir / "run-report.md"
    if report.is_file():
        text = report.read_text(encoding="utf-8")
    else:
        text = (base / "templates" / "run-report.md").read_text(encoding="utf-8")
    text = _fill_metrics(text, metrics)
    text = _upsert_section(text, "Журнал стадий", _render_stage_journal(run.stages))
    text = _upsert_section(text, "Итерации и повторы", _render_iterations(run.journal))
    run_dir.mkdir(parents=True, exist_ok=True)
    report.write_text(text, encoding="utf-8")
    return report

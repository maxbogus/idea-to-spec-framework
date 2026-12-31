"""Стенд замеров гейта (слой C): воспроизводимый отчёт вместо ручных чисел.

Зачем. Замер подачи гейта (пять вариантов A–E, `plan/e2e-gates/README.md`)
существовал только ручными числами: воспроизвести их было нечем (F055), а
разметка 34 пунктов (E2E-GATES-0.2) опиралась на эти абзацы. Здесь тот же
замер становится машинным отчётом:

- подачи A–E объявлены в `prompts/gate-feeds.yaml` и рендерятся
  `render_gate_submission(..., feed=...)`;
- `run_bench` гоняет гейты (`run_gate`) по прогонам × гейтам × подачам и
  считает метрики подачи: контракт соблюдён, с первой попытки, ложные провалы;
- ложный провал — это `detect_evidence_contradictions` (evidence цитирует
  подтверждение при `fail`) плюс расхождение «модель fail → код pass»
  (`overrides`), то есть провал, который снят машинным вердиктом;
- `compare_to_reference` ловит расхождение «ручные числа ↔ воспроизводимый
  отчёт» — это и есть детектор ложных провалов отчёта против эталона.

Два транспорта (модель инъектируется, как в `gate_runner`):

- `mock_transport_factory` — детерминированный стендовый ответ, функция
  подачи и видимого чеклиста; нужен для `make bench-gate` (зелёный в CI);
- `live_transport_factory` — реальная модель Ollama (`make bench-gate-live`).

Внимание: mock-транспорт — не модель. Он проверяет проводку (рендер подачи →
вызов гейта → слияние → детектор → агрегация) и воспроизводим, но числа
реального замера даёт только живой прогон.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from idea_to_spec.gate_checklists import (
    gate_names,
    load_feed_configs,
    validate_gate_payload,
)
from idea_to_spec.gate_runner import (
    GateRunResult,
    detect_evidence_contradictions,
    run_gate,
)
from idea_to_spec.paths import EVAL_BENCH_GOLDEN_FILE, REPO_ROOT

#: Транспорт на тройку «подача, прогон, гейт»: bench создаёт его на вызов.
TransportFactory = Callable[[str, str, str], Callable[[str], str]]

#: Разбор подачи, которую получает стендовый транспорт.
_GATE_RE = re.compile(r"^ГЕЙТ:\s*(\S+)", re.M)
_RETURN_TO_RE = re.compile(r"^КУДА ВОЗВРАЩАТЬ:\s*([^,\n]+)", re.M)
_ITEM_RE = re.compile(r"^- ([A-Z]{2}-\d+) — ")
_CHECKLIST_HEADER = "ЧЕКЛИСТ"

#: Метрики подачи, которые сравниваются с эталоном.
_METRICS: tuple[str, ...] = ("contract_ok", "first_attempt", "false_failures")


@dataclass(frozen=True)
class BenchRun:
    """Эталонный прогон на входе стенда.

    Attributes:
        name: Имя прогона (`auto-005`).
        directory: Каталог прогона.
    """

    name: str
    directory: Path


@dataclass(frozen=True)
class FeedMetrics:
    """Метрики одной подачи на множестве «прогоны × гейты».

    Attributes:
        feed: Идентификатор подачи.
        gates: Сколько гейтов прогнано (прогоны × гейты).
        contract_ok: Гейтов с соблюдённым контрактом `checks[]`.
        first_attempt: Гейтов, валидных с первой попытки (без ремонта).
        false_failures: Ложных провалов (evidence против статуса + код→pass).
    """

    feed: str
    gates: int
    contract_ok: int
    first_attempt: int
    false_failures: int

    def as_dict(self) -> dict[str, int]:
        """Сериализовать метрики в словарь отчёта."""
        return {
            "gates": self.gates,
            "contract_ok": self.contract_ok,
            "first_attempt": self.first_attempt,
            "false_failures": self.false_failures,
        }


@dataclass(frozen=True)
class BenchReport:
    """Отчёт стенда: метрики по каждой подаче.

    Attributes:
        gates_total: Всего вызовов гейта (прогоны × гейты).
        runs: Имена прогонов в отчёте.
        feeds: «id подачи → метрики».
    """

    gates_total: int
    runs: tuple[str, ...]
    feeds: dict[str, FeedMetrics]


def _collect_artifacts(run_dir: Path) -> dict[str, str]:
    """Собрать markdown-артефакты прогона для подачи гейту (как в pipeline).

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

    Args:
        run_dir: Каталог прогона.

    Returns:
        Отображение «id пункта → (status, reason)»; пусто, если каталога нет.
    """
    if not run_dir.is_dir():
        return {}
    from check_run import machine_gate_verdicts

    return machine_gate_verdicts(run_dir)


def _contract_ok(result: GateRunResult, gate: str) -> bool:
    """Контракт гейта соблюдён: вердикт полный и согласованный.

    `GateRunResult.ok` смешивает нарушение контракта и ложный провал (детектор
    кладёт противоречия в `problems`), поэтому контракт проверяется отдельно —
    тем же `validate_gate_payload`, что и везде.

    Args:
        result: Итог вызова гейта.
        gate: Имя гейта.

    Returns:
        True, если вердикт есть и контракт выполнен.
    """
    if result.payload is None:
        return False
    return not validate_gate_payload(result.payload, gate)


def _false_failures(result: GateRunResult) -> int:
    """Сколько ложных провалов в вердикте гейта.

    Два источника: `detect_evidence_contradictions` (evidence цитирует
    подтверждение при `fail`) и машинные расхождения «модель fail → код pass»
    (ложный провал снят кодом). Считается только по состоявшемуся вердикту.

    Args:
        result: Итог вызова гейта.

    Returns:
        Число ложных провалов.
    """
    if result.payload is None:
        return 0
    count = len(detect_evidence_contradictions(result.payload))
    count += sum(1 for line in result.overrides if "→ код pass" in line)
    return count


def _visible_items(prompt: str) -> list[str]:
    """Пункты чеклиста, которые видит модель в поданном промпте.

    Берутся только строки блока `ЧЕКЛИСТ` — до первой пустой строки. Иначе
    строка вида `- UC-3 — …` из прозы артефакта читается как пункт чеклиста
    (проверено на auto-001: `use-cases.md` даёт её для SA-gate).

    Args:
        prompt: Подача, которую получил бы транспорт.

    Returns:
        Идентификаторы пунктов в порядке подачи.
    """
    items: list[str] = []
    in_checklist = False
    for line in prompt.splitlines():
        if line.startswith(_CHECKLIST_HEADER):
            in_checklist = True
            continue
        if not in_checklist:
            continue
        match = _ITEM_RE.match(line)
        if match:
            items.append(match.group(1))
        else:
            break
    return items


def _mock_reply(feed_id: str, gate: str, prompt: str) -> str:
    """Детерминированный стендовый ответ модели (не модель — проверка проводки).

    Ответ зависит от подачи, гейта и списка пунктов чеклиста **в промпте**.
    Поэтому изменение рендера подачи меняет отчёт: регрессия ловится снимком
    `eval/golden/bench-gate.json`, а не глазами.

    Args:
        feed_id: Идентификатор подачи (`A`…`E`).
        gate: Имя гейта (резерв, если в промпте не нашлось `ГЕЙТ:`).
        prompt: Подача, которую получил бы транспорт.

    Returns:
        JSON-объект вердикта гейта (строка).
    """
    gate_match = _GATE_RE.search(prompt)
    gate_name = gate_match.group(1) if gate_match else gate
    visible = _visible_items(prompt)
    return_to_match = _RETURN_TO_RE.search(prompt)
    return_to = return_to_match.group(1).strip() if return_to_match else ""
    if not visible:
        return "{}"

    gate_hash = int(hashlib.sha256(f"{feed_id}|{gate_name}".encode()).hexdigest(), 16)
    # Подача A (склейка без заголовков) на части гейтов теряет пункт чеклиста —
    # стендовый аналог худшей подачи. Это не утверждение о модели.
    drop_last = feed_id == "A" and gate_hash % 3 == 0
    items = visible[:-1] if (drop_last and len(visible) > 1) else visible

    checks: list[dict[str, Any]] = []
    for item_id in items:
        item_hash = int(
            hashlib.sha256(f"{feed_id}|{gate_name}|{item_id}".encode()).hexdigest(), 16
        )
        if item_hash % 13 == 0:
            checks.append(
                {
                    "id": item_id,
                    "status": "fail",
                    "evidence": "в артефакте строка подтверждает пункт",
                }
            )
        else:
            checks.append(
                {"id": item_id, "status": "pass", "evidence": "подтверждено стендом"}
            )
    failed = sorted(check["id"] for check in checks if check["status"] == "fail")
    return json.dumps(
        {
            "gate": gate_name,
            "status": "failed" if failed else "passed",
            "checks": checks,
            "missing": failed,
            "return_to": return_to if failed else "",
        },
        ensure_ascii=False,
    )


def mock_transport_factory(feed_id: str, run_name: str, gate: str) -> Callable[[str], str]:
    """Детерминированный стендовый транспорт для `make bench-gate`.

    Args:
        feed_id: Идентификатор подачи (`A`…`E`).
        run_name: Имя прогона (в ответ не входит — нужен лишь контракт фабрики).
        gate: Имя гейта.

    Returns:
        Функцию «промпт → сырой ответ модели».
    """

    def respond(prompt: str) -> str:
        return _mock_reply(feed_id, gate, prompt)

    return respond


def live_transport_factory(
    model: str,
    options: Mapping[str, Any] | None = None,
) -> TransportFactory:
    """Транспорт реальной модели (Ollama) для `make bench-gate-live`.

    Args:
        model: Тег модели в Ollama.
        options: Дополнительные опции генерации (temperature, seed, …).

    Returns:
        Фабрику транспорта «промпт → сырой ответ модели».
    """
    config: dict[str, Any] = {
        "model": model,
        "temperature": 0,
        "top_p": 1,
        "num_ctx": 16384,
        "think": False,
        "seed": 0,
    }
    if options:
        config.update(options)

    def factory(feed_id: str, run_name: str, gate: str) -> Callable[[str], str]:
        name = f"bench-{feed_id}-{run_name}-{gate}"

        def call(prompt: str) -> str:
            from idea_to_spec import ollama_client

            reply = ollama_client.call_guarded(prompt, {"config": config}, name=name)
            return reply.text

        return call

    return factory


def run_bench(
    runs: Sequence[BenchRun],
    feed_ids: Sequence[str] | None = None,
    transport_factory: TransportFactory | None = None,
    root: Path | None = None,
) -> BenchReport:
    """Прогнать гейты по подачам A–E и вернуть метрики.

    Args:
        runs: Эталонные прогоны.
        feed_ids: Подачи (по умолчанию все из `gate-feeds.yaml`).
        transport_factory: Фабрика транспорта модели; по умолчанию — стендовая
            (`mock_transport_factory`).
        root: Корень репозитория.

    Returns:
        Отчёт: по каждой подаче — контракт, первая попытка, ложные провалы.
    """
    base = root or REPO_ROOT
    feeds = load_feed_configs(base)
    selected = [feeds[feed_id] for feed_id in (feed_ids or list(feeds))]
    gates = list(gate_names(base))
    factory = transport_factory or mock_transport_factory

    prepared = [
        (run.name, _collect_artifacts(run.directory), _machine_verdicts(run.directory))
        for run in runs
    ]

    metrics: dict[str, FeedMetrics] = {}
    for feed in selected:
        contract = first_attempt = false_failures = gates_run = 0
        for run_name, artifacts, machine in prepared:
            for gate in gates:
                transport = factory(feed.id, run_name, gate)
                result = run_gate(
                    gate,
                    artifacts,
                    transport,
                    machine_verdicts=machine,
                    root=base,
                    feed=feed,
                )
                gates_run += 1
                if _contract_ok(result, gate):
                    contract += 1
                    false_failures += _false_failures(result)
                if result.attempts == 1:
                    first_attempt += 1
        metrics[feed.id] = FeedMetrics(
            feed=feed.id,
            gates=gates_run,
            contract_ok=contract,
            first_attempt=first_attempt,
            false_failures=false_failures,
        )
    return BenchReport(
        gates_total=len(runs) * len(gates),
        runs=tuple(run.name for run in runs),
        feeds=metrics,
    )


def discover_runs(output_root: Path) -> list[BenchRun]:
    """Найти прогоны для стенда: каталоги с `validation-report.md`.

    Args:
        output_root: Каталог с прогонами (`output`).

    Returns:
        Прогоны в отсортированном порядке.
    """
    runs: list[BenchRun] = []
    if output_root.is_dir():
        for run_dir in sorted(path for path in output_root.iterdir() if path.is_dir()):
            if (run_dir / "validation-report.md").is_file():
                runs.append(BenchRun(name=run_dir.name, directory=run_dir))
    return runs


def report_to_dict(report: BenchReport) -> dict[str, Any]:
    """Сериализовать отчёт стенда в JSON-совместимый словарь.

    Args:
        report: Отчёт стенда.

    Returns:
        Словарь с `schema_version`, `gates_total`, `runs` и `feeds`.
    """
    return {
        "schema_version": 1,
        "gates_total": report.gates_total,
        "runs": list(report.runs),
        "feeds": {feed_id: metrics.as_dict() for feed_id, metrics in report.feeds.items()},
    }


def load_golden(path: Path | None = None) -> dict[str, Any]:
    """Прочитать golden стенда (`eval/golden/bench-gate.json`).

    Args:
        path: Путь к файлу (по умолчанию — репозиторный golden).

    Returns:
        Разобранный объект с `manual_reference` и `mock_snapshot`.
    """
    target = path or EVAL_BENCH_GOLDEN_FILE
    return cast(dict[str, Any], json.loads(target.read_text(encoding="utf-8")))


def compare_to_reference(
    report: Mapping[str, Any],
    reference: Mapping[str, Any],
) -> list[str]:
    """Найти расхождения «отчёт стенда ↔ эталонные (ручные) числа».

    Это детектор ложных провалов отчёта: ручные числа из плана
    (`manual_reference`) обязаны совпадать с воспроизводимым отчётом. Любое
    расхождение по подаче или метрике — проблема, а не «допустимая
    погрешность»: либо стенд, либо записанная цифра врёт.

    Args:
        report: Отчёт стенда (`report_to_dict`).
        reference: Эталон (`manual_reference` или `mock_snapshot`).

    Returns:
        Список расхождений; пусто — числа сходятся.
    """
    report_feeds = report.get("feeds")
    reference_feeds = reference.get("feeds")
    if not isinstance(report_feeds, Mapping) or not isinstance(reference_feeds, Mapping):
        return ["отчёт или эталон без блока feeds"]
    problems: list[str] = []
    for feed_id in sorted(reference_feeds):
        expected = reference_feeds[feed_id]
        actual = report_feeds.get(feed_id)
        if not isinstance(expected, Mapping):
            continue
        if not isinstance(actual, Mapping):
            problems.append(f"{feed_id}: подача отсутствует в отчёте")
            continue
        for metric in _METRICS:
            want = expected.get(metric)
            if want is None:
                continue  # ручное число не измерено (прочерк в таблице)
            got = actual.get(metric)
            if got != want:
                problems.append(f"{feed_id}.{metric}: отчёт {got} != ручные числа {want}")
    return problems

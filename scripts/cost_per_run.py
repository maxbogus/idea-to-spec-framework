"""Стоимость прогона по ролям: токены, время, цена (QUAL-0.3).

Зачем. Наблюдаемость вызова уже есть: `prompt_eval_count`, `eval_count`,
`done_reason`, трейс в `docs/evaluation/traces/`. Но прогон не отвечает на
вопрос «сколько это стоило» — ни в токенах по ролям, ни в деньгах: без этого
режимы (`auto`/`chat`/`hybrid`) сравниваются только как «дольше/короче».

Что делает:
- читает JSONL-трейс и агрегирует по ролям: вызовов, промпт-токенов
  (`prompt_eval_count`), ответ-токенов (`eval_count`), секунд;
- цену берёт из тарифа `eval/prices.yaml` (`price_per_1k_in/out`); тарифа нет —
  «нет данных», а не ноль; локальная модель — нулевой тариф с пометкой
  «локально»;
- выводит таблицу (markdown) и JSON прогона; `--run-dir` — раздел в
  `run-report.md`.

Секунды: интервал трейса, отнесённый к вызову (разница с предыдущим по
времени вызовом), поэтому сумма по ролям равна общему времени прогона.

Запуск: `python3 scripts/cost_per_run.py docs/evaluation/traces/qwen3-8b.jsonl`
        `python3 scripts/cost_per_run.py <trace.jsonl> --run-dir output/auto-007`
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

_REPO_DIR = str(Path(__file__).resolve().parent.parent)
if _REPO_DIR not in sys.path:
    sys.path.insert(0, _REPO_DIR)

from idea_to_spec.paths import EVAL_DIR, REPO_ROOT  # noqa: E402

#: Значение «тарифа нет» — не 0: выдуманная цена хуже отсутствующей.
NO_DATA = "нет данных"
#: Пометка локального тарифа.
LOCAL_LABEL = "локально"
#: Путь к тарифам по умолчанию.
PRICES_FILE = EVAL_DIR / "prices.yaml"
#: Заголовок раздела в `run-report.md`.
SECTION_TITLE = "Стоимость прогона по ролям"

#: Разрыв между записями больше часа — граница между прогонами (файл трейса
#: append-only и общий на тег модели): в «время» такой простой не входит.
MAX_GAP_SECONDS = 3600.0


@dataclass(frozen=True)
class RoleCost:
    """Агрегаты стоимости по роли (или итог по прогону)."""

    role: str
    calls: int
    prompt_tokens: int
    eval_tokens: int
    seconds: float
    price_usd: float | None
    local: bool


def _parse_ts(value: Any) -> datetime | None:
    """Разобрать ISO-время трейса в наивный UTC (для разницы)."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def role_of(record: Mapping[str, Any]) -> str:
    """Роль вызова из записи трейса: префикс `call` до первого дефиса."""
    call = str(record.get("call") or "")
    if "-" in call:
        return call.split("-", 1)[0]
    return call or "unknown"


def load_trace(path: Path) -> list[dict[str, Any]]:
    """Прочитать JSONL-трейс (битые строки пропускаются)."""
    if not path.is_file():
        raise FileNotFoundError(f"нет трейса: {path}")
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            records.append(payload)
    return records


def load_prices(path: Path) -> dict[str, dict[str, Any]]:
    """Тарифы из YAML: `{model: {price_per_1k_in, price_per_1k_out, local?}}`."""
    if not path.is_file():
        return {}
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(payload, dict):
        return {}
    return {str(model): dict(entry) for model, entry in payload.items() if isinstance(entry, dict)}


def detect_model(records: Sequence[Mapping[str, Any]]) -> str | None:
    """Единственная модель трейса (или `None`, если моделей несколько/нет)."""
    models = {str(r.get("model")) for r in records if r.get("model")}
    if len(models) == 1:
        return next(iter(models))
    return None


def tariff_for(
    model: str | None, prices: Mapping[str, Mapping[str, Any]]
) -> tuple[float, float, bool] | None:
    """Тариф модели `(price_per_1k_in, price_per_1k_out, local)` или `None`."""
    if not model:
        return None
    entry = prices.get(model)
    if not isinstance(entry, Mapping):
        return None
    try:
        per_in = float(entry["price_per_1k_in"])
        per_out = float(entry["price_per_1k_out"])
    except (KeyError, TypeError, ValueError):
        return None
    return per_in, per_out, bool(entry.get("local"))


def price_of(
    prompt_tokens: int,
    eval_tokens: int,
    tariff: tuple[float, float, bool] | None,
) -> float | None:
    """Цена по тарифу за 1k токенов; `None`, если тарифа нет."""
    if tariff is None:
        return None
    per_in, per_out, _local = tariff
    return round((prompt_tokens * per_in + eval_tokens * per_out) / 1000.0, 6)


def _timed_deltas(records: Sequence[Mapping[str, Any]]) -> list[tuple[str, float]]:
    """Пары (роль, секунды): интервал до предыдущего вызова, без простоев."""
    moments: list[tuple[datetime, str]] = []
    for record in records:
        moment = _parse_ts(record.get("ts"))
        if moment is not None:
            moments.append((moment, role_of(record)))
    moments.sort(key=lambda pair: pair[0])
    timed: list[tuple[str, float]] = []
    for previous, current in itertools.pairwise(moments):
        delta = (current[0] - previous[0]).total_seconds()
        if 0 < delta <= MAX_GAP_SECONDS:
            timed.append((current[1], delta))
    return timed


def aggregate(
    records: Sequence[Mapping[str, Any]],
    *,
    tariff: tuple[float, float, bool] | None = None,
) -> list[RoleCost]:
    """Свернуть записи трейса в стоимость по ролям.

    Args:
        records: Записи трейса (dict из JSONL).
        tariff: `(price_per_1k_in, price_per_1k_out, local)` или `None`
            (тарифа нет → цена «нет данных»).

    Returns:
        Строки по ролям, отсортированные по имени роли.
    """
    buckets: dict[str, dict[str, float]] = {}
    for record in records:
        role = role_of(record)
        bucket = buckets.setdefault(role, {"calls": 0, "prompt": 0, "eval": 0, "seconds": 0.0})
        bucket["calls"] += 1
        bucket["prompt"] += int(record.get("prompt_eval_count") or 0)
        bucket["eval"] += int(record.get("eval_count") or 0)
    for role, delta in _timed_deltas(records):
        buckets[role]["seconds"] += delta
    rows: list[RoleCost] = []
    for role in sorted(buckets):
        bucket = buckets[role]
        prompt_tokens = int(bucket["prompt"])
        eval_tokens = int(bucket["eval"])
        rows.append(
            RoleCost(
                role=role,
                calls=int(bucket["calls"]),
                prompt_tokens=prompt_tokens,
                eval_tokens=eval_tokens,
                seconds=round(bucket["seconds"], 1),
                price_usd=price_of(prompt_tokens, eval_tokens, tariff),
                local=bool(tariff and tariff[2]),
            )
        )
    return rows


def total_of(
    records: Sequence[Mapping[str, Any]],
    *,
    tariff: tuple[float, float, bool] | None = None,
) -> RoleCost:
    """Итог по прогону, посчитанный напрямую из записей (не из строк ролей)."""
    seconds = sum(delta for _role, delta in _timed_deltas(records))
    prompt_tokens = sum(int(r.get("prompt_eval_count") or 0) for r in records)
    eval_tokens = sum(int(r.get("eval_count") or 0) for r in records)
    return RoleCost(
        role="ИТОГО",
        calls=len(records),
        prompt_tokens=prompt_tokens,
        eval_tokens=eval_tokens,
        seconds=round(seconds, 1),
        price_usd=price_of(prompt_tokens, eval_tokens, tariff),
        local=bool(tariff and tariff[2]),
    )


def _price_cell(row: RoleCost) -> str:
    """Ячейка цены: «нет данных», «0.0000 (локально)» или число."""
    if row.price_usd is None:
        return NO_DATA
    if row.local:
        return f"{row.price_usd:.4f} ({LOCAL_LABEL})"
    return f"{row.price_usd:.4f}"


def render_table(rows: Sequence[RoleCost], total: RoleCost | None = None) -> str:
    """Таблица «роль → токены, время, цена» (markdown)."""
    lines = [
        "| Роль | Вызовов | Токены (вход) | Токены (выход) | Время, с | Цена, $ |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row.role} | {row.calls} | {row.prompt_tokens} | {row.eval_tokens} "
            f"| {row.seconds:.1f} | {_price_cell(row)} |"
        )
    if total is not None:
        lines.append(
            f"| {total.role} | {total.calls} | {total.prompt_tokens} "
            f"| {total.eval_tokens} | {total.seconds:.1f} | {_price_cell(total)} |"
        )
    return "\n".join(lines)


def to_payload(rows: Sequence[RoleCost], total: RoleCost, *, model: str | None) -> dict[str, Any]:
    """JSON прогона: модель, строки по ролям и итог."""
    return {
        "model": model,
        "roles": [asdict(row) for row in rows],
        "total": asdict(total),
    }


def upsert_section(text: str, title: str, body: str) -> str:
    """Заменить раздел `## <title>` или дописать его в конец отчёта."""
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
        if lines[index].lstrip().startswith("#"):
            end = index
            break
    merged = [*lines[:start], heading, "", body, "", *lines[end:]]
    return "\n".join(merged).rstrip() + "\n"


def write_run_report(run_dir: Path, body: str) -> Path:
    """Обновить раздел стоимости в `run-report.md` прогона."""
    report = run_dir / "run-report.md"
    if report.is_file():
        text = report.read_text(encoding="utf-8")
    else:
        text = (REPO_ROOT / "templates" / "run-report.md").read_text(encoding="utf-8")
    report.write_text(upsert_section(text, SECTION_TITLE, body), encoding="utf-8")
    return report


def main(argv: list[str]) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(description="Стоимость прогона по ролям (QUAL-0.3)")
    parser.add_argument("trace", help="JSONL-трейс: docs/evaluation/traces/<tag>.jsonl")
    parser.add_argument("--prices", default=str(PRICES_FILE), help="YAML с тарифами")
    parser.add_argument("--run-dir", help="Каталог прогона: обновить run-report.md")
    parser.add_argument("--json", action="store_true", help="Напечатать JSON прогона")
    args = parser.parse_args(argv[1:])

    try:
        records = load_trace(Path(args.trace))
    except FileNotFoundError as exc:
        print(f"cost-per-run: FAILED — {exc}", file=sys.stderr)
        return 1
    prices = load_prices(Path(args.prices))
    model = detect_model(records)
    tariff = tariff_for(model, prices)
    rows = aggregate(records, tariff=tariff)
    total = total_of(records, tariff=tariff)
    if args.run_dir:
        report = write_run_report(Path(args.run_dir), render_table(rows, total))
        print(f"cost-per-run: раздел «{SECTION_TITLE}» обновлён: {report}")
    if args.json:
        print(json.dumps(to_payload(rows, total, model=model), ensure_ascii=False, indent=2))
    elif not args.run_dir:
        print(render_table(rows, total))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

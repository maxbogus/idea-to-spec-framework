"""LANG-0.1, вариант 2: RU-база против пивота «вход -> EN» на подмножестве ORCH.

Это спайк-замер, а НЕ слой перевода: переводится только ВХОД кейса (RU -> EN),
промпты роли и общие правила остаются русскими.

Шаги:
- prep:  берёт кейсы eval/cases/roles.jsonl со scenario=ORCH (N=13 >= 10),
         переводит input (RU -> EN) локальной моделью и пишет копию кейсов
         с английским входом (контракт и его русские ассерты не меняются);
- run:   гоняет promptfoo два раза — RU (кейсы как есть) и EN (переведённый
         вход) — той же командой, что make eval-target (FILTER=scenario=ORCH),
         с раздельными отчётами и трейсами в logs/lang-0.1/;
- score: считает метрики раздельно (структурная корректность: JSON parse,
         role_schema, field coverage; семантика: контрактные ассерты
         promptfoo) + токены из трейса и сверяет с порогом D039.

Запуск:
    python3 scripts/lang_pivot_spike.py prep
    python3 scripts/lang_pivot_spike.py run
    python3 scripts/lang_pivot_spike.py score
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from idea_to_spec.semantic_check import load_payload, run_semantic_check  # noqa: E402

LOGS = _ROOT / "logs" / "lang-0.1"
CASES = _ROOT / "eval" / "cases" / "roles.jsonl"
ORCH_RU = LOGS / "cases-orch-ru.jsonl"
ORCH_EN = LOGS / "cases-orch-en.jsonl"
TRANSLATIONS = LOGS / "translations.json"
PROMPTFOO = _ROOT / "node_modules" / ".bin" / "promptfoo"
MODEL = "qwen3:8b"
FILTER = "scenario=ORCH"


def _orch_cases() -> list[dict[str, Any]]:
    """Кейсы подмножества: scenario=ORCH из eval/cases/roles.jsonl."""
    rows: list[dict[str, Any]] = []
    for line in CASES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if (row.get("vars") or {}).get("scenario") == "ORCH":
            rows.append(row)
    return rows


def translate(text: str) -> str:
    """Перевести русский текст в английский локальной моделью (temp=0)."""
    from idea_to_spec.ollama_client import chat

    prompt = (
        "Translate the following Russian text into English. Keep the meaning exact; "
        "keep numbers, identifiers and proper names as-is. "
        "Return ONLY the translation, without quotes or commentary.\n\n" + text
    )
    options = {
        "config": {
            "model": MODEL,
            "temperature": 0,
            "num_predict": 512,
            "num_ctx": 4096,
            "think": False,
        }
    }
    reply = chat(prompt, options)
    return reply.text.strip()


def prep() -> int:
    """Построить RU- и EN-подмножества кейсов (переведён только input)."""
    LOGS.mkdir(parents=True, exist_ok=True)
    cache: dict[str, str] = {}
    if TRANSLATIONS.is_file():
        cache = json.loads(TRANSLATIONS.read_text(encoding="utf-8"))
    cases = _orch_cases()
    ru_lines: list[str] = []
    en_lines: list[str] = []
    for row in cases:
        vars_block = row.get("vars") or {}
        case_id = str(vars_block.get("id"))
        contract = json.loads(vars_block.get("contract") or "{}")
        original = str(contract.get("input") or vars_block.get("input") or "")
        translated = cache.get(case_id) or translate(original)
        cache[case_id] = translated
        ru_lines.append(json.dumps(row, ensure_ascii=False))
        en_row = json.loads(json.dumps(row))
        en_vars = en_row["vars"]
        en_vars["input"] = translated
        contract_en = json.loads(en_vars["contract"])
        contract_en["input"] = translated
        en_vars["contract"] = json.dumps(contract_en, ensure_ascii=False)
        en_lines.append(json.dumps(en_row, ensure_ascii=False))
    TRANSLATIONS.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    ORCH_RU.write_text("\n".join(ru_lines) + "\n", encoding="utf-8")
    ORCH_EN.write_text("\n".join(en_lines) + "\n", encoding="utf-8")
    print(f"prep: {len(cases)} cases -> {ORCH_RU.name}, {ORCH_EN.name} ({len(cache)} translations)")
    return 0


def _config_for(cases_file: Path, out: Path) -> Path:
    """Сгенерировать конфиг promptfoo с tests на файл подмножества."""
    from make_eval_config import build_config

    template = (_ROOT / "eval" / "promptfooconfig.yaml").read_text(encoding="utf-8")
    config = build_config(template, MODEL, _ROOT)
    roles_uri = str((_ROOT / "eval" / "cases" / "roles.jsonl").resolve())
    config = config.replace(roles_uri, str(cases_file.resolve()))
    out.write_text(config, encoding="utf-8")
    return out


def _run_promptfoo(config: Path, report: Path, trace: Path, raw: Path) -> None:
    """Запустить promptfoo — та же команда, что make eval-target, но со своими отчётом и трейсом."""
    env = os.environ.copy()
    env["ITSF_TRACE"] = str(trace)
    env["ITSF_RAW_DIR"] = str(raw)
    cmd = [
        str(PROMPTFOO),
        "eval",
        "-c",
        str(config),
        "--no-cache",
        "--no-progress-bar",
        "--filter-metadata",
        FILTER,
        "-o",
        str(report),
    ]
    print("run:", " ".join(cmd))
    subprocess.run(cmd, env=env, cwd=str(_ROOT), check=False)


def run() -> int:
    """Два прогона promptfoo: RU-база и EN-пивот (вход переведён)."""
    for cases in (ORCH_RU, ORCH_EN):
        if not cases.is_file():
            print(f"run: нет {cases} - сначала prep", file=sys.stderr)
            return 1
    for tag, cases in (("ru", ORCH_RU), ("en", ORCH_EN)):
        config = _config_for(cases, LOGS / f"config-{tag}.yaml")
        _run_promptfoo(
            config,
            LOGS / f"report-{tag}.json",
            LOGS / f"trace-{tag}.jsonl",
            LOGS / f"raw-{tag}",
        )
    return 0


def _contract(item: dict[str, Any]) -> dict[str, Any]:
    """Контракт кейса из строки promptfoo."""
    try:
        parsed = json.loads((item.get("vars") or {}).get("contract") or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _field_coverage(output: str, fields: list[str]) -> float:
    """Доля обязательных полей, встречающихся в ответе (как в JS-ассерте)."""
    if not fields:
        return 1.0
    hits = sum(1 for f in fields if f'"{f}"' in output or f"{f}:" in output)
    return hits / len(fields)


def _tokens(trace: Path) -> tuple[int, int, int]:
    """(prompt_eval, eval, calls) из трейса прогона."""
    prompt = ev = calls = 0
    if trace.is_file():
        for line in trace.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            prompt += int(rec.get("prompt_eval_count") or 0)
            ev += int(rec.get("eval_count") or 0)
            calls += 1
    return prompt, ev, calls


def _metrics(report: Path, trace: Path) -> dict[str, Any]:
    """Структурная корректность и семантика (контрактные ассерты) + токены."""
    payload = json.loads(report.read_text(encoding="utf-8"))
    items = payload["results"]["results"]
    total = len(items)
    parsed_ok = role_ok = semantic_ok = struct_ok = 0
    coverage_sum = 0.0
    per_case: dict[str, dict[str, Any]] = {}
    for item in items:
        contract = _contract(item)
        case_id = str((item.get("vars") or {}).get("id") or "")
        output = str((item.get("response") or {}).get("output") or "")
        mode = str((item.get("vars") or {}).get("mode") or "")
        parsed = load_payload(output) is not None
        role_problems = run_semantic_check(
            "role_schema", output, mode, role=contract.get("role", "")
        )
        coverage = _field_coverage(output, list(contract.get("expected_fields") or []))
        struct_case = parsed and not role_problems and coverage >= 1.0
        parsed_ok += int(parsed)
        role_ok += int(not role_problems)
        coverage_sum += coverage
        struct_ok += int(struct_case)
        semantic_ok += int(bool(item.get("success")))
        per_case[case_id] = {
            "json_valid": parsed,
            "role_schema": not role_problems,
            "field_coverage": round(coverage, 3),
            "semantic": bool(item.get("success")),
        }
    prompt, ev, calls = _tokens(trace)
    return {
        "cases": total,
        "json_valid": parsed_ok,
        "role_schema": role_ok,
        "field_coverage": round(coverage_sum / total, 3) if total else 0.0,
        "structural_ok": struct_ok,
        "semantic_ok": semantic_ok,
        "prompt_tokens": prompt,
        "eval_tokens": ev,
        "calls": calls,
        "per_case": per_case,
    }


def score() -> int:
    """Свести метрики RU и EN и вынести вердикт по порогу D039."""
    ru = _metrics(LOGS / "report-ru.json", LOGS / "trace-ru.jsonl")
    en = _metrics(LOGS / "report-en.json", LOGS / "trace-en.jsonl")

    def _pct(value: int, total: int) -> str:
        return f"{value}/{total} ({(100.0 * value / total if total else 0):.1f}%)"

    print(f"{'metric':<18}{'RU':<22}{'EN':<22}")
    print(f"{'cases':<18}{ru['cases']:<22}{en['cases']:<22}")
    for key in ("json_valid", "role_schema", "structural_ok", "semantic_ok"):
        print(f"{key:<18}{_pct(ru[key], ru['cases']):<22}{_pct(en[key], en['cases']):<22}")
    print(f"{'field_coverage':<18}{ru['field_coverage']:<22}{en['field_coverage']:<22}")
    print(f"{'prompt_tokens':<18}{ru['prompt_tokens']:<22}{en['prompt_tokens']:<22}")
    print(f"{'eval_tokens':<18}{ru['eval_tokens']:<22}{en['eval_tokens']:<22}")

    (LOGS / "result.json").write_text(
        json.dumps({"ru": ru, "en": en}, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    total = ru["cases"]
    semantic_ok = en["semantic_ok"] >= ru["semantic_ok"]
    delta_cases = en["structural_ok"] - ru["structural_ok"]
    delta_pp = 100.0 * delta_cases / total if total else 0.0
    structural_up = delta_pp >= 15.0 or delta_cases >= 2
    verdict = "go" if semantic_ok and structural_up else "no-go"
    print(
        f"semantic_en>=semantic_ru: {semantic_ok}; "
        f"structural delta: {delta_cases} cases ({delta_pp:.1f} pp)"
    )
    print(f"LANG-0.1 verdict (D039): {verdict}")
    return 0


def main(argv: list[str]) -> int:
    """CLI: prep | run | score."""
    parser = argparse.ArgumentParser(description="LANG-0.1 spike (вариант 2, вход -> EN)")
    parser.add_argument("step", choices=("prep", "run", "score"))
    args = parser.parse_args(argv[1:])
    if args.step == "prep":
        return prep()
    if args.step == "run":
        return run()
    return score()


if __name__ == "__main__":
    sys.exit(main(sys.argv))

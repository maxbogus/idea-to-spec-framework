"""Машинный выход гейтов: `--json` рядом с человеческим текстом (DX-0.1).

Зачем. Контракт MCP-тулов (`M-0.2`) разбирает человекочитаемый stdout четырёх
гейтов: любая правка формулировки ломает тулу — и узнаётся это в другом
репозитории. Тест фиксирует две вещи сразу:

1. `--json` отдаёт схему `{schema_version, ok, problems, details}` — по ней
   читает машина;
2. человеческий текст без флага не изменился — по нему читает человек, и
   побайтовая обратная совместимость проверяется сравнением stdout.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from idea_to_spec.gate_checklists import gate_spec
from idea_to_spec.json_output import SCHEMA_VERSION

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
#: Эталонный согласованный прогон: `make check-run RUN=auto-001` зелёный.
RUN = "output/auto-001"


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Запустить скрипт гейта и вернуть результат процесса."""
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=REPO_ROOT,
        check=False,
    )


def _validate_envelope(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    """Проверить общий конверт `--json` и вернуть разобранный ответ."""
    payload: Any = json.loads(completed.stdout)
    assert isinstance(payload, dict)
    assert payload["schema_version"] == SCHEMA_VERSION
    assert isinstance(payload["problems"], list)
    # `ok` — это «проблем нет», а не «код 0»: у check-dor код зависит от --strict.
    assert payload["ok"] is (len(payload["problems"]) == 0)
    assert isinstance(payload["details"], dict)
    return payload


def _valid_gate_file(tmp_path: Path, gate: str = "BA-gate") -> Path:
    """Собрать валидный ответ гейта (все пункты `pass`) во временный JSON."""
    spec = gate_spec(gate)
    checks = [
        {"id": item.id, "status": "pass", "evidence": "подтверждено"} for item in spec.items
    ]
    payload = {"gate": gate, "status": "passed", "checks": checks, "missing": [], "return_to": ""}
    path = tmp_path / "gate.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


# --- машинный конверт ------------------------------------------------------


def test_check_run_json_envelope() -> None:
    """`check_run --json` отдаёт конверт с `details.run_dir`."""
    completed = _run("check_run.py", RUN, "--json")
    payload = _validate_envelope(completed)
    assert completed.returncode == 0
    assert payload["details"]["run_dir"] == RUN


def test_check_gate_json_envelope(tmp_path: Path) -> None:
    """`check_gate --json` на валидном ответе отдаёт конверт."""
    gate = _valid_gate_file(tmp_path)
    completed = _run("check_gate.py", str(gate), "--gate", "BA-gate", "--json")
    payload = _validate_envelope(completed)
    assert completed.returncode == 0
    assert payload["details"]["file"] == str(gate)


def test_check_dor_json_envelope() -> None:
    """`check_dor --json` отдаёт конверт с профилем и счётчиками."""
    completed = _run("check_dor.py", RUN, "--json")
    payload = _validate_envelope(completed)
    details = payload["details"]
    assert details["run_dir"] == RUN
    assert isinstance(details["expected"], list)
    assert isinstance(details["present"], int)


def test_list_runs_json_envelope() -> None:
    """`list_runs --json` отдаёт конверт со счётчиком рядом со списком."""
    completed = _run("list_runs.py", "output", "--json")
    payload = _validate_envelope(completed)
    details = payload["details"]
    assert completed.returncode == 0
    assert details["out_root"] == "output"
    assert details["run_count"] == len(details["runs"])


def test_list_runs_json_reports_missing_root(tmp_path: Path) -> None:
    """Ошибка — структурированная (`ok:false`), а не исключение наружу."""
    missing = tmp_path / "no-such-root"
    completed = _run("list_runs.py", str(missing), "--json")
    payload = _validate_envelope(completed)
    assert payload["ok"] is False
    assert completed.returncode == 1


# --- обратная совместимость: без флага человек-читаемый текст --------------


def test_check_run_human_stdout_unchanged() -> None:
    """Человеческий вывод `check_run` побайтово прежний."""
    completed = _run("check_run.py", RUN)
    assert completed.stdout == f"check-run: OK ({RUN})\n"
    assert "schema_version" not in completed.stdout


def test_check_gate_human_stdout_unchanged(tmp_path: Path) -> None:
    """Человеческий вывод `check_gate` побайтово прежний."""
    gate = _valid_gate_file(tmp_path)
    completed = _run("check_gate.py", str(gate), "--gate", "BA-gate")
    assert completed.stdout == f"check-gate: OK ({gate})\n"
    assert "schema_version" not in completed.stdout


def test_check_dor_human_stdout_stays_human() -> None:
    """Без флага `check_dor` печатает текст, а не JSON."""
    completed = _run("check_dor.py", RUN)
    assert completed.stdout.startswith("check-dor: ")
    assert "schema_version" not in completed.stdout
    assert not completed.stdout.lstrip().startswith("{")


def test_list_runs_human_stdout_unchanged(tmp_path: Path) -> None:
    """Без флага `list_runs` печатает прогоны по одному в строке."""
    root = tmp_path / "runs"
    for name in ("beta", "alpha"):
        run_dir = root / name
        run_dir.mkdir(parents=True)
        (run_dir / "run-report.md").write_text("| Модель | x |\n", encoding="utf-8")
    completed = _run("list_runs.py", str(root))
    assert completed.stdout == "alpha\nbeta\n"
    assert "schema_version" not in completed.stdout

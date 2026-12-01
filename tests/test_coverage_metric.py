"""Метрика покрытия полей ответа ролей и порог (TRUST-0.1).

Зачем. Покрытие — единственное число, на котором держится клейм «проверяемая
спецификация», и до этой задачи оно нигде не проверялось: 19 из 66 покрыто,
47 нет, и в трёх местах было написано разное (F064). Порог превращает число в
обязательство: следующая задача потока не может уронить покрытие молча.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import check_artifact_contract as cac

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def report() -> cac.CoverageReport:
    """Покрытие на текущем контракте."""

    contract = cac.load_contract(REPO_ROOT / cac.CONTRACT_PATH)
    schema_fields = cac._schema_fields(REPO_ROOT)
    return cac.coverage_report(contract, schema_fields)


def test_totals_add_up(report: cac.CoverageReport) -> None:
    """Покрыто + непокрыто = всего, и по ролям сходится с итогом."""

    by_role = report["by_role"]
    assert isinstance(by_role, dict)
    assert report["total"] == sum(int(item["total"]) for item in by_role.values())
    assert report["covered"] == sum(int(item["covered"]) for item in by_role.values())
    uncovered = report["uncovered"]
    assert isinstance(uncovered, list)
    assert report["covered"] + len(uncovered) == report["total"]
    assert report["percent"] == pytest.approx(
        100.0 * report["covered"] / report["total"], abs=0.05
    )


def test_threshold_passes_at_declared_level(report: cac.CoverageReport) -> None:
    """Порог, равный текущему покрытию, не роняет гейт."""

    covered = report["covered"]
    contract = {"coverage": {"min_covered": covered}}
    assert cac.check_coverage_threshold(contract, report) == []


def test_threshold_fails_when_coverage_drops(report: cac.CoverageReport) -> None:
    """Снижение покрытия на одно поле — падение с внятным сообщением."""

    covered = report["covered"]
    contract = {"coverage": {"min_covered": covered + 1}}
    problems = cac.check_coverage_threshold(contract, report)
    assert len(problems) == 1
    assert str(covered) in problems[0] and str(covered + 1) in problems[0]


def test_missing_threshold_is_declared_as_a_problem(report: cac.CoverageReport) -> None:
    """Порог объявлен в контракте: без него метрика — наблюдение, а не гейт."""

    problems = cac.check_coverage_threshold({}, report)
    assert len(problems) == 1
    assert "min_covered" in problems[0]


def test_json_output_is_machine_readable() -> None:
    """`--json` отдаёт схему с версией: это контракт для MCP-тулов."""

    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "check_artifact_contract.py"), "--json"],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=REPO_ROOT,
        check=False,
    )
    payload = json.loads(completed.stdout)
    assert payload["schema_version"] == "1"
    assert payload["ok"] is (completed.returncode == 0)
    coverage = payload["coverage"]
    assert coverage["covered"] <= coverage["total"]
    assert isinstance(payload["problems"], list)

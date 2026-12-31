"""Риск-метрики и калибровка порога (ATOM-5.3).

AUC/Gini/KS (ранговые метрики), риск-вес PD×LGD×EAD и rank=riskScore/effort,
confidence → непрерывный скор; калибровка порога на golden-наборе
(`eval/golden/calibration.json`): max F1 при FPR == 0.
"""

from __future__ import annotations

import json
from typing import Any, cast

import pytest

from idea_to_spec.metrics import (
    auc,
    calibrate_threshold,
    confidence_score,
    expected_loss,
    gini,
    ks,
    risk_rank,
    severity_lgd,
)
from idea_to_spec.paths import EVAL_CALIBRATION_GOLDEN_FILE

# --- AUC / Gini / KS ---------------------------------------------------------


def test_auc_perfect_ranking_is_one() -> None:
    """Идеальное ранжирование (позитивы выше негативов) → AUC = 1.0."""
    assert auc([0.9, 0.8, 0.7, 0.6], [True, True, False, False]) == pytest.approx(1.0)


def test_auc_ties_contribute_half() -> None:
    """Связи score дают вклад 0.5: (1.0 vs 0.5) win + (0.5 vs 0.5) tie → 0.75."""
    assert auc([1.0, 0.5, 0.5], [True, True, False]) == pytest.approx(0.75)


def test_auc_degenerate_is_half() -> None:
    """Нет негативов (или позитивов) → AUC = 0.5."""
    assert auc([0.1, 0.2], [True, True]) == 0.5
    assert auc([0.1, 0.2], [False, False]) == 0.5


def test_auc_rejects_bad_args() -> None:
    """Разная длина / пустой вход — ValueError."""
    with pytest.raises(ValueError):
        auc([0.1, 0.2], [True])
    with pytest.raises(ValueError):
        auc([], [])


def test_gini_is_two_auc_minus_one() -> None:
    """Gini = 2·AUC − 1."""
    assert gini(0.5) == pytest.approx(0.0)
    assert gini(1.0) == pytest.approx(1.0)
    assert gini(0.75) == pytest.approx(0.5)


def test_ks_perfect_separation_is_one() -> None:
    """Полное разделение TPR−FPR = 1.0 → KS = 1.0."""
    assert ks([1.0, 0.0], [True, False]) == pytest.approx(1.0)


def test_ks_no_separation_is_zero() -> None:
    """Одинаковые score у позитива и негатива → KS = 0."""
    assert ks([0.5, 0.5], [True, False]) == pytest.approx(0.0)


def test_ks_degenerate_is_zero() -> None:
    """Вырожденный вход → KS = 0.0."""
    assert ks([0.1, 0.2], [True, True]) == 0.0


def test_ks_rejects_bad_args() -> None:
    """Разная длина / пустой вход — ValueError."""
    with pytest.raises(ValueError):
        ks([0.1], [True, False])
    with pytest.raises(ValueError):
        ks([], [])


# --- риск-вес и ранжирование -------------------------------------------------


def test_confidence_score_mapping() -> None:
    """confidence → непрерывный скор: confirmed 1.0, suspected 0.5, иначе 0."""
    assert confidence_score("confirmed") == 1.0
    assert confidence_score("suspected") == 0.5
    assert confidence_score("unknown") == 0.0
    assert confidence_score("CONFIRMED") == 1.0
    assert confidence_score("что-то") == 0.0


def test_severity_lgd_mapping() -> None:
    """severity → LGD: blocker 1.0, major 0.5, minor 0.25, иначе 0."""
    assert severity_lgd("blocker") == 1.0
    assert severity_lgd("major") == 0.5
    assert severity_lgd("minor") == 0.25
    assert severity_lgd("nope") == 0.0


def test_expected_loss_multiplies() -> None:
    """EL = PD × LGD × EAD."""
    assert expected_loss(0.8, 0.5, 1.0) == pytest.approx(0.4)
    assert expected_loss(1.0, 1.0, 2.0) == pytest.approx(2.0)


def test_risk_rank_divides_and_guards_zero() -> None:
    """rank = riskScore / effort; effort ≤ 0 → 0.0."""
    assert risk_rank(0.4, 2.0) == pytest.approx(0.2)
    assert risk_rank(0.4, 0.0) == 0.0
    assert risk_rank(0.4, -1.0) == 0.0


# --- калибровка порога -------------------------------------------------------


def test_calibrate_threshold_prefers_zero_fpr() -> None:
    """FPR == 0 важнее max F1: порог 1.0 (F1 0.8, FPR 0) выбран вместо 0.5 (0.857, FPR 0.25)."""
    scores = [1.0, 1.0, 0.5, 0.5, 0.0, 0.0, 0.0]
    labels = [True, True, True, False, False, False, False]
    threshold, metrics = calibrate_threshold(scores, labels)
    assert threshold == 1.0
    assert metrics["fpr"] == 0.0
    assert metrics["f1"] == pytest.approx(0.8)


def test_calibrate_threshold_falls_back_to_max_f1() -> None:
    """Если порога с FPR == 0 нет — берётся максимальный F1."""
    scores = [1.0, 0.9, 0.8]
    labels = [False, True, True]
    # самый высокий score у негатива → FPR == 0 недостижим; max F1 — порог 0.8
    threshold, metrics = calibrate_threshold(scores, labels)
    assert threshold == 0.8
    assert metrics["f1"] == pytest.approx(0.8)


def test_calibrate_threshold_rejects_bad_args() -> None:
    """Разная длина / пустой вход — ValueError."""
    with pytest.raises(ValueError):
        calibrate_threshold([0.1], [True, False])
    with pytest.raises(ValueError):
        calibrate_threshold([], [])


# --- golden-набор калибровки -------------------------------------------------


def _golden() -> dict[str, Any]:
    """Прочитать golden-набор калибровки."""
    return cast(
        dict[str, Any],
        json.loads(EVAL_CALIBRATION_GOLDEN_FILE.read_text(encoding="utf-8")),
    )


def test_golden_calibration_matches_expected() -> None:
    """Golden-набор: скор из confidence → AUC/Gini/KS и порог сходятся."""
    golden = _golden()
    items = golden["items"]
    scores = [confidence_score(str(item["confidence"])) for item in items]
    labels = [bool(item["label"]) for item in items]
    expected = golden["expected"]

    positives = sum(1 for label in labels if label)
    assert positives == expected["positives"]
    assert len(labels) - positives == expected["negatives"]
    auc_value = auc(scores, labels)
    assert auc_value == pytest.approx(expected["auc"])
    assert gini(auc_value) == pytest.approx(expected["gini"])
    assert ks(scores, labels) == pytest.approx(expected["ks"])

    threshold, metrics = calibrate_threshold(scores, labels)
    assert threshold == expected["threshold"]
    for key, value in expected["threshold_metrics"].items():
        assert metrics[key] == pytest.approx(value), key


def test_golden_risk_example() -> None:
    """Golden-пример: expected_loss(PD, LGD, EAD) и rank = risk / effort."""
    risk = _golden()["risk_example"]
    score = expected_loss(float(risk["pd"]), severity_lgd(str(risk["severity"])), float(risk["ead"]))
    assert score == pytest.approx(risk["expected_risk_score"])
    assert risk_rank(score, float(risk["effort"])) == pytest.approx(risk["expected_rank"])

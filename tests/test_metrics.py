"""Проверки метрик оценки (scripts/idea_to_spec/metrics.py).

Метрики переиспользованы из README мока (кредитный скоринг + uplift) там, где
они применимы к методологии фреймворка: точность попаданий промптов в контракт
(precision/recall/F1, PR-AUC), дрейф промптов между версиями (PSI), регрессия
версий (vintage/roll-rate) и планирование мощности A/B (MDE/power/CUPED).
"""

from __future__ import annotations

import pytest

from idea_to_spec.metrics import (
    cuped_adjustment,
    f1_score,
    minimum_detectable_effect,
    pr_auc,
    precision,
    psi,
    recall,
    required_sample_size,
    vintage_roll_rate,
)

# --- precision / recall / f1 -------------------------------------------------


def test_precision_recall_f1_basic() -> None:
    """precision = tp/(tp+fp), recall = tp/(tp+fn), f1 — их гармоника."""
    assert precision(3, 1) == pytest.approx(0.75)
    assert recall(3, 1) == pytest.approx(0.75)
    assert f1_score(0.75, 0.75) == pytest.approx(0.75)


def test_precision_recall_zero_denominators() -> None:
    """Пустые знаменатели — 0.0, а не деление на ноль."""
    assert precision(0, 0) == 0.0
    assert recall(0, 0) == 0.0
    assert f1_score(0.0, 0.0) == 0.0


def test_f1_is_harmonic_mean() -> None:
    """f1(1.0, 0.5) = 2*1*0.5/(1+0.5) = 2/3."""
    assert f1_score(1.0, 0.5) == pytest.approx(2 / 3)


# --- pr_auc ------------------------------------------------------------------


def test_pr_auc_perfect_ranking_is_one() -> None:
    """Идеальное ранжирование (все позитивы выше негативов) → PR-AUC = 1."""
    scores = [0.9, 0.8, 0.7, 0.6]
    labels = [True, True, False, False]
    assert pr_auc(scores, labels) == pytest.approx(1.0)


def test_pr_auc_worse_than_perfect() -> None:
    """Перемешанное ранжирование ниже идеального."""
    scores = [0.9, 0.8, 0.7, 0.6]
    labels = [True, False, True, False]
    value = pr_auc(scores, labels)
    assert value < 0.9
    assert value == pytest.approx(0.7917, abs=1e-3)


def test_pr_auc_degenerate_labels() -> None:
    """Нет позитивов → 0; все позитивы → 1."""
    assert pr_auc([0.1, 0.2], [False, False]) == 0.0
    assert pr_auc([0.1, 0.2], [True, True]) == pytest.approx(1.0)


# --- psi ---------------------------------------------------------------------


def test_psi_identical_distributions_is_zero() -> None:
    """Одинаковые распределения — дрейфа нет (PSI = 0)."""
    assert psi([0.5, 0.5], [0.5, 0.5]) == pytest.approx(0.0, abs=1e-9)


def test_psi_detects_shift_above_threshold() -> None:
    """Сдвиг [0.5,0.5] → [0.9,0.1] даёт PSI > 0.25 (порог дрейфа из README)."""
    value = psi([0.5, 0.5], [0.9, 0.1])
    assert value > 0.25
    assert value == pytest.approx(0.8789, abs=1e-3)


def test_psi_length_mismatch_raises() -> None:
    """Разная длина распределений — ошибка, а не тихий мусор."""
    with pytest.raises(ValueError):
        psi([0.5, 0.5], [1.0, 0.0, 0.0])


# --- vintage / roll rate -----------------------------------------------------


def test_vintage_roll_rate_counts() -> None:
    """roll_rate = доля регрессий среди прошедших ранее."""
    previous = {"a": True, "b": True, "c": False}
    current = {"a": True, "b": False, "c": True}
    result = vintage_roll_rate(previous, current)
    assert result["common"] == 3
    assert result["regressed"] == 1
    assert result["improved"] == 1
    assert result["roll_rate"] == pytest.approx(0.5)
    assert result["improvement_rate"] == pytest.approx(1.0)


def test_vintage_roll_rate_ignores_unseen_cases() -> None:
    """Кейсы, которых нет в обеих версиях, в знаменатель не попадают."""
    previous = {"a": True}
    current = {"a": True, "b": True}
    result = vintage_roll_rate(previous, current)
    assert result["common"] == 1
    assert result["regressed"] == 0
    assert result["improvement_rate"] == 0.0


def test_vintage_roll_rate_empty_handles_zero_division() -> None:
    """Пустая когорта — нули, без деления на ноль."""
    result = vintage_roll_rate({}, {})
    assert result["common"] == 0
    assert result["roll_rate"] == 0.0
    assert result["improvement_rate"] == 0.0


# --- mde / power / cuped -----------------------------------------------------


def test_required_sample_size_decreases_with_larger_mde() -> None:
    """Больший эффект требует меньше наблюдений."""
    n_small = required_sample_size(0.5, 0.02)
    n_large = required_sample_size(0.5, 0.10)
    assert n_large < n_small
    assert n_large > 0


def test_mde_inverts_sample_size() -> None:
    """MDE — обратная к размеру выборки: подставляем n, получаем тот же delta."""
    n = required_sample_size(0.5, 0.10)
    mde = minimum_detectable_effect(0.5, n)
    assert mde == pytest.approx(0.10, abs=0.01)


def test_required_sample_size_rejects_bad_args() -> None:
    """Нулевой/недопустимый эффект и граничные доли — ошибка."""
    with pytest.raises(ValueError):
        required_sample_size(0.5, 0.0)
    with pytest.raises(ValueError):
        required_sample_size(1.0, 0.1)
    with pytest.raises(ValueError):
        required_sample_size(0.5, 0.6)


def test_cuped_reduces_variance_when_correlated() -> None:
    """При сильной корреляции ковариаты с исходом CUPED снимает почти всю дисперсию."""
    covariate = [1.0, 2.0, 3.0, 4.0, 5.0]
    outcome = [x * 2.0 + 0.1 for x in covariate]
    result = cuped_adjustment(outcome, covariate)
    assert result["variance_reduction"] > 0.9
    assert result["theta"] == pytest.approx(2.0, abs=0.1)


def test_cuped_zero_variance_covariate_is_safe() -> None:
    """Нулевая дисперсия ковариаты — theta=0, без деления на ноль."""
    result = cuped_adjustment([1.0, 2.0, 3.0], [5.0, 5.0, 5.0])
    assert result["theta"] == 0.0
    assert result["variance_reduction"] == 0.0

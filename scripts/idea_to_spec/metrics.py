"""Метрики оценки качества промптов и предсказаний (stdlib-only).

Зачем модуль. README мока задаёт цепочку «метрика → деньги → дизайн →
мониторинг». Для фреймворка применимы не все её метрики: скоринг и P&L — нет,
но классификация попаданий, дрейф и планирование A/B — да. Модуль переиспользует
их там, где они честно вычислимы на данных eval (отчёт promptfoo + контракты
кейсов), и не выдумывает там, где нужного сигнала нет (AUC/Gini/KS, калибровка —
они требуют непрерывного скора, которого детерминированный eval не даёт).

Принцип. Чистый stdlib (`math`, `statistics.NormalDist`) — без numpy/scipy/pandas:
runtime-зависимость пакета остаётся `pyyaml`. Функции низкоуровневые и
детерминированные; извлечение данных из отчёта живёт в `summarize_eval.py`.

Словарь (README мок → здесь):
- precision / recall / F1 — попадание промпта в контракт (IR-разрез: relevant =
  обязательные пункты `must_contain`, retrieved = всё, что модель выдала);
- pr_auc — площадь под PR-кривой по (score, label), для редкого позитива;
- psi — индекс стабильности распределения (дрейф между версиями промптов),
  порог `PSI_DRIFT_THRESHOLD = 0.25`;
- vintage_roll_rate — регрессия между версиями промпта: прошло → упало;
- required_sample_size / minimum_detectable_effect / cuped_adjustment —
  планирование мощности A/B (`make eval-compare`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from statistics import NormalDist

#: Порог дрейфа PSI из README: > 0.25 — значимый сдвиг распределения,
#: нужен разбор (в моке — переобучение/пересчёт; здесь — ревизия промпта).
PSI_DRIFT_THRESHOLD = 0.25


def precision(tp: int, fp: int) -> float:
    """Точность среди выданного: tp / (tp + fp).

    Args:
        tp: Истинно положительные (обязательный пункт присутствует).
        fp: Ложноположительные (запрещённый пункт присутствует).

    Returns:
        Доля в [0, 1]; 0.0 при пустом знаменателе.
    """
    total = tp + fp
    return tp / total if total else 0.0


def recall(tp: int, fn: int) -> float:
    """Полнота обязательного: tp / (tp + fn).

    Args:
        tp: Обязательный пункт присутствует.
        fn: Обязательный пункт отсутствует (пропуск).

    Returns:
        Доля в [0, 1]; 0.0 при пустом знаменателе.
    """
    total = tp + fn
    return tp / total if total else 0.0


def f1_score(precision_value: float, recall_value: float) -> float:
    """Гармоническое среднее precision и recall.

    Args:
        precision_value: Точность.
        recall_value: Полнота.

    Returns:
        F1 в [0, 1]; 0.0, если обе метрики нулевые.
    """
    total = precision_value + recall_value
    return 2 * precision_value * recall_value / total if total else 0.0


def pr_auc(scores: Sequence[float], labels: Sequence[bool]) -> float:
    """Площадь под precision-recall кривой (трапеции, по убыванию score).

    Аргументы — пары (score, label): score — ранжирующая оценка, label —
    истинный положительный класс (например, «редкий негативный сценарий»).
    При отсутствии позитивов возвращается 0.0; при всех позитивах — 1.0.

    Args:
        scores: Оценки (ранжирование от высоких к низким).
        labels: Истинные метки того же размера.

    Returns:
        PR-AUC в [0, 1].

    Raises:
        ValueError: Если длины не совпадают или списки пусты.
    """
    if len(scores) != len(labels):
        raise ValueError("scores и labels разной длины")
    if not scores:
        raise ValueError("пустой вход")
    pairs = sorted(zip(scores, labels, strict=True), key=lambda t: t[0], reverse=True)
    total_pos = sum(1 for _, label in pairs if label)
    if total_pos == 0:
        return 0.0
    tp = 0
    fp = 0
    prev_recall = 0.0
    prev_precision = 1.0
    area = 0.0
    for _, label in pairs:
        if label:
            tp += 1
        else:
            fp += 1
        cur_precision = tp / (tp + fp)
        cur_recall = tp / total_pos
        area += (cur_recall - prev_recall) * (cur_precision + prev_precision) / 2
        prev_recall = cur_recall
        prev_precision = cur_precision
    return area


def psi(
    expected: Sequence[float],
    actual: Sequence[float],
    *,
    epsilon: float = 1e-6,
) -> float:
    """Population Stability Index между двумя распределениями (по долям).

    Каждое значение — вес/счётчик бина; оба вектора нормируются в доли.
    Формула: sum (a - e) * ln(a / e) с отсечкой epsilon от нуля.

    Args:
        expected: Базовое распределение (веса или доли бинов).
        actual: Текущее распределение той же формы.
        epsilon: Защита от log(0) и деления на ноль.

    Returns:
        PSI >= 0; 0.0 — распределения совпадают.

    Raises:
        ValueError: Если формы разной длины, пусты или сумма <= 0.
    """
    if len(expected) != len(actual):
        raise ValueError("распределения разной длины")
    if not expected:
        raise ValueError("пустое распределение")
    total_e = sum(expected)
    total_a = sum(actual)
    if total_e <= 0 or total_a <= 0:
        raise ValueError("сумма распределения должна быть положительной")
    result = 0.0
    for e_value, a_value in zip(expected, actual, strict=True):
        e_prop = max(e_value / total_e, epsilon)
        a_prop = max(a_value / total_a, epsilon)
        result += (a_prop - e_prop) * math.log(a_prop / e_prop)
    return result


def vintage_roll_rate(
    previous: Mapping[str, bool],
    current: Mapping[str, bool],
) -> dict[str, int | float]:
    """Регрессия между двумя версиями промпта (когорта = версия).

    «Vintage» — версия промпта; «roll rate» — доля прошедших кейсов, которые
    на следующей версии упали. Смотрим только пересечение кейсов.

    Args:
        previous: Кейс → прошёл ли на прошлой версии.
        current: Кейс → прошёл ли на текущей версии.

    Returns:
        Словарь: ``common``, ``regressed``, ``improved``, ``unchanged_pass``,
        ``unchanged_fail``, ``roll_rate``, ``improvement_rate``.
    """
    common = sorted(previous.keys() & current.keys())
    regressed = sum(1 for case in common if previous[case] and not current[case])
    improved = sum(1 for case in common if not previous[case] and current[case])
    unchanged_pass = sum(1 for case in common if previous[case] and current[case])
    unchanged_fail = sum(1 for case in common if not previous[case] and not current[case])
    prev_pass = regressed + unchanged_pass
    prev_fail = improved + unchanged_fail
    return {
        "common": len(common),
        "regressed": regressed,
        "improved": improved,
        "unchanged_pass": unchanged_pass,
        "unchanged_fail": unchanged_fail,
        "roll_rate": regressed / prev_pass if prev_pass else 0.0,
        "improvement_rate": improved / prev_fail if prev_fail else 0.0,
    }


def _z_critical(alpha: float, power: float) -> tuple[float, float]:
    """Критические значения z для двустороннего теста и мощности.

    Args:
        alpha: Уровень значимости (обычно 0.05).
        power: Мощность 1 - beta (обычно 0.8).

    Returns:
        Пара (z_{1-alpha/2}, z_{power}).
    """
    normal = NormalDist()
    return normal.inv_cdf(1 - alpha / 2), normal.inv_cdf(power)


def required_sample_size(
    baseline_rate: float,
    mde: float,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> int:
    """Размер выборки на плечо для обнаружения абсолютного MDE (две доли).

    Args:
        baseline_rate: Базовая доля (0 < p < 1), например pass_rate.
        mde: Минимальный детектируемый абсолютный прирост (0 < mde).
        alpha: Уровень значимости.
        power: Мощность.

    Returns:
        Целое число наблюдений на плечо (ceil).

    Raises:
        ValueError: Если доли/эффект вне допустимого диапазона.
    """
    if not 0.0 < baseline_rate < 1.0:
        raise ValueError("baseline_rate должна быть в (0, 1)")
    if mde <= 0.0:
        raise ValueError("mde должен быть положительным")
    p2 = baseline_rate + mde
    if p2 > 1.0:
        raise ValueError("baseline_rate + mde выходит за 1")
    p_bar = (baseline_rate + p2) / 2
    z_alpha, z_beta = _z_critical(alpha, power)
    spread = z_alpha * math.sqrt(2 * p_bar * (1 - p_bar)) + z_beta * math.sqrt(
        baseline_rate * (1 - baseline_rate) + p2 * (1 - p2)
    )
    return math.ceil(spread**2 / mde**2)


def minimum_detectable_effect(
    baseline_rate: float,
    n_per_arm: int,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> float:
    """Минимальный детектируемый абсолютный эффект при заданном размере выборки.

    Обратная к ``required_sample_size``: ищется минимальный MDE, для которого
    выборки ``n_per_arm`` хватает.

    Args:
        baseline_rate: Базовая доля (0 < p < 1).
        n_per_arm: Наблюдений на плечо.
        alpha: Уровень значимости.
        power: Мощность.

    Returns:
        Абсолютный MDE (доля).

    Raises:
        ValueError: Если размер выборки <= 0 или доля вне (0, 1).
    """
    if not 0.0 < baseline_rate < 1.0:
        raise ValueError("baseline_rate должна быть в (0, 1)")
    if n_per_arm <= 0:
        raise ValueError("n_per_arm должен быть положительным")
    low = 1e-6
    high = 1.0 - baseline_rate
    for _ in range(100):
        mid = (low + high) / 2
        try:
            needed = required_sample_size(baseline_rate, mid, alpha=alpha, power=power)
        except ValueError:
            high = mid
            continue
        if needed > n_per_arm:
            low = mid
        else:
            high = mid
    return high


def cuped_adjustment(
    outcome: Sequence[float],
    covariate: Sequence[float],
) -> dict[str, float]:
    """CUPED: доля снимаемой дисперсии по ковариате до эксперимента.

    Применяется к A/B-сравнению версий: ковариата (например, базовая сложность
    сценария) снижает дисперсию исхода. Возвращается theta, корреляция и доля
    снятой дисперсии (rho^2), на которую сокращается требуемый размер выборки.

    Args:
        outcome: Значения исхода.
        covariate: Значения ковариаты того же размера.

    Returns:
        Словарь ``theta``, ``correlation``, ``variance_reduction``.

    Raises:
        ValueError: Если длины не совпадают или меньше двух точек.
    """
    if len(outcome) != len(covariate):
        raise ValueError("outcome и covariate разной длины")
    n = len(outcome)
    if n < 2:
        raise ValueError("нужно минимум две точки")
    mean_y = sum(outcome) / n
    mean_x = sum(covariate) / n
    covariance = sum(
        (y - mean_y) * (x - mean_x) for y, x in zip(outcome, covariate, strict=True)
    ) / (n - 1)
    var_y = sum((y - mean_y) ** 2 for y in outcome) / (n - 1)
    var_x = sum((x - mean_x) ** 2 for x in covariate) / (n - 1)
    theta = covariance / var_x if var_x else 0.0
    if var_x and var_y:
        correlation = covariance / math.sqrt(var_x * var_y)
        variance_reduction = correlation * correlation
    else:
        correlation = 0.0
        variance_reduction = 0.0
    return {
        "theta": theta,
        "correlation": correlation,
        "variance_reduction": variance_reduction,
    }

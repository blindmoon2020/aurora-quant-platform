"""Probability of Backtest Overfitting via CSCV."""

from __future__ import annotations

import itertools
import math
from statistics import median
from typing import Dict, List, Sequence

from .. import stats


def _sr(returns: Sequence[float]) -> float:
    if len(returns) < 2:
        return 0.0
    sd = stats.stdev(returns)
    if sd == 0.0:
        return 0.0
    return stats.mean(returns) / sd


def cscv_pbo(
    returns_matrix: Sequence[Sequence[float]],
    n_splits: int = 8,
    max_combinations: int = 200,
) -> Dict[str, float]:
    """Compute CSCV probability of backtest overfitting across configurations."""
    if not returns_matrix:
        raise ValueError("no configurations")
    n_obs = len(returns_matrix[0])
    if n_obs == 0 or any(len(row) != n_obs for row in returns_matrix):
        raise ValueError("all configurations must cover the same non-empty bars")
    n_configs = len(returns_matrix)
    if n_configs < 2:
        raise ValueError("PBO needs at least two configurations")
    if n_splits < 2 or n_splits % 2 != 0:
        raise ValueError("n_splits must be an even integer >= 2")
    if n_obs < n_splits * 2:
        raise ValueError("not enough observations for requested n_splits")
    if max_combinations < 1:
        raise ValueError("max_combinations must be >= 1")

    blocks = [
        list(range(i * n_obs // n_splits, (i + 1) * n_obs // n_splits))
        for i in range(n_splits)
    ]
    combos = list(itertools.combinations(range(n_splits), n_splits // 2))
    if len(combos) > max_combinations:
        step = len(combos) / max_combinations
        combos = [combos[int(i * step)] for i in range(max_combinations)]

    below_median = 0
    logits: List[float] = []
    for combo in combos:
        combo_set = set(combo)
        is_idx = [idx for b in combo for idx in blocks[b]]
        oos_idx = [idx for b in range(n_splits) if b not in combo_set for idx in blocks[b]]
        is_sr = [_sr([row[i] for i in is_idx]) for row in returns_matrix]
        best = max(range(n_configs), key=lambda k: is_sr[k])
        oos_perf = [_sr([row[i] for i in oos_idx]) for row in returns_matrix]
        rank = sum(1 for v in oos_perf if v <= oos_perf[best])
        omega = min(max(rank / (n_configs + 1), 1e-6), 1.0 - 1e-6)
        logit = math.log(omega / (1.0 - omega))
        logits.append(logit)
        if omega <= 0.5:
            below_median += 1

    return {
        "pbo": below_median / len(combos),
        "combinations": float(len(combos)),
        "n_configs": float(n_configs),
        "median_logit": median(logits),
        "median_oos_rank": median([1.0 / (1.0 + math.exp(-x)) for x in logits]),
    }

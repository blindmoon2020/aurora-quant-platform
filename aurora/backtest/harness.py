"""Unified study evaluation harness: walk-forward, drawdown/Sharpe, PBO, and verdict."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence

from aurora.stats import max_drawdown, sharpe
from aurora.strategies.verdict import funding_verdict
from aurora.validation.pbo import cscv_pbo


@dataclass(frozen=True)
class StudySummary:
    oos_sharpe: float
    max_dd: float
    pbo: float
    verdict: object


def evaluate_study(
    oos_returns: Sequence[float],
    equity_curve: Sequence[float],
    config_returns_matrix: Sequence[Sequence[float]],
    periods_per_year: float = 252.0,
    n_splits: int = 8,
    max_combinations: int = 200,
) -> StudySummary:
    """Compute standard study metrics in one place without duplicating loops."""
    sr = sharpe(oos_returns, periods_per_year=periods_per_year)
    mdd = max_drawdown(equity_curve)
    pbo_res = cscv_pbo(
        config_returns_matrix,
        n_splits=n_splits,
        max_combinations=max_combinations,
    )
    verdict = funding_verdict(
        sharpe_ratio=sr,
        max_drawdown=mdd,
        pbo=pbo_res["pbo"],
    )
    return StudySummary(
        oos_sharpe=sr,
        max_dd=mdd,
        pbo=pbo_res["pbo"],
        verdict=verdict,
    )

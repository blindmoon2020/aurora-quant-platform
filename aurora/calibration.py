"""Calibrating cost from fills instead of trusting an unverified assumption."""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
from typing import Iterable, List, Optional, Sequence

MIN_OBSERVATIONS = 30
T_THRESHOLD = 2.0
PRIOR_WEIGHT = 30.0
BPS = 10_000.0


def slippage_bps(decision_price: float, fill_price: float, is_buy: bool = True) -> float:
    """Positive = paid worse than decided."""
    if decision_price <= 0 or fill_price <= 0:
        raise ValueError("prices must be positive")
    raw = (fill_price - decision_price) / decision_price * BPS
    return raw if is_buy else -raw


def measure(fills: Iterable[tuple]) -> List[float]:
    """Convert (decision_price, fill_price, is_buy) tuples into signed bps."""
    return [slippage_bps(d, f, b) for d, f, b in fills]


@dataclass(frozen=True)
class Calibration:
    n: int
    mean_bps: Optional[float]
    stderr_bps: Optional[float]
    t_stat: Optional[float]
    assumption_bps: float
    calibrated_bps: float
    confident: bool
    verdict: str

    def summary(self) -> str:
        if not self.n or self.mean_bps is None:
            return f"uncalibrated: 0 fills, keeping the {self.assumption_bps:.1f} bps assumption"
        stderr_str = f"{self.stderr_bps:.2f}" if self.stderr_bps is not None else "n/a"
        t_str = f"{self.t_stat:+.2f}" if self.t_stat is not None else "n/a"
        base = (
            f"{self.n} fills, mean {self.mean_bps:+.1f} bps "
            f"(se {stderr_str}, t {t_str}), using {self.calibrated_bps:.1f} bps"
        )
        return base + ("" if self.confident else " [UNCONFIRMED: assumption dominates]")


def calibrate(
    observations: Sequence[float],
    assumption_bps: float = 10.0,
    prior_weight: float = PRIOR_WEIGHT,
) -> Calibration:
    obs = [float(x) for x in observations]
    n = len(obs)
    if n == 0:
        return Calibration(0, None, None, None, assumption_bps, assumption_bps, False, "uncalibrated")

    mean = sum(obs) / n
    stderr: Optional[float]
    t_stat: Optional[float]
    if n > 1:
        var = sum((x - mean) ** 2 for x in obs) / (n - 1)
        stderr = sqrt(var / n)
        if stderr > 0:
            t_stat = (mean - assumption_bps) / stderr
        else:
            t_stat = 0.0 if abs(mean - assumption_bps) <= 1e-9 else (
                1e9 if mean > assumption_bps else -1e9
            )
    else:
        stderr = None
        t_stat = None

    blended = (mean * n + assumption_bps * prior_weight) / (n + prior_weight)
    confident = n >= MIN_OBSERVATIONS and t_stat is not None and abs(t_stat) >= T_THRESHOLD
    used = blended if confident else max(assumption_bps, blended)
    verdict = (
        "measured cost differs from the assumption: adopt the blend"
        if confident
        else f"insufficient evidence ({n}/{MIN_OBSERVATIONS} fills or |t|<{T_THRESHOLD}): "
        "assumption kept, and raised if fills were worse"
    )
    return Calibration(n, mean, stderr, t_stat, assumption_bps, used, confident, verdict)

"""Advanced technical analysis built from measurable, falsifiable definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, List, Optional, Sequence, Tuple

RISE = "صعودی"
FALL = "نزولی"
RANGE = "خنثی/رنج"
BREAK_UP = "شکست صعودی"
BREAK_DOWN = "شکست نزولی"
INSIDE = "داخل دامنه"


@dataclass(frozen=True)
class Swing:
    index: int
    price: float
    kind: str  # "high" or "low"


@dataclass
class TechnicalRead:
    symbol: str
    structure: str
    breakout: str
    atr_pct: Optional[float]
    rsi_value: Optional[float]
    poc: Optional[float]
    value_area: Optional[Tuple[float, float]]
    price_vs_poc_pct: Optional[float]
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def line(self) -> str:
        bits = [f"ساختار {self.structure}", f"دامنه: {self.breakout}"]
        if self.atr_pct is not None:
            bits.append(f"ATR {self.atr_pct:.2f}%")
        if self.rsi_value is not None:
            bits.append(f"RSI {self.rsi_value:.0f}")
        if self.price_vs_poc_pct is not None:
            bits.append(f"{self.price_vs_poc_pct:+.1f}% نسبت به POC")
        return f"{self.symbol}: " + "، ".join(bits)


def swing_points(values: Sequence[float], k: int = 2) -> List[Swing]:
    """Local extrema against k bars on both sides (no lookahead on last k bars)."""
    if k < 1:
        raise ValueError("k باید حداقل ۱ باشد")
    seq = list(values)
    out: List[Swing] = []
    for i in range(k, len(seq) - k):
        window = seq[i - k : i + k + 1]
        if not all(math.isfinite(x) for x in window):
            continue
        if seq[i] == max(window) and window.count(seq[i]) == 1:
            out.append(Swing(i, float(seq[i]), "high"))
        elif seq[i] == min(window) and window.count(seq[i]) == 1:
            out.append(Swing(i, float(seq[i]), "low"))
    return out


def trend_structure(swings: Sequence[Swing]) -> str:
    """Higher highs + higher lows -> uptrend; lower highs + lower lows -> downtrend."""
    highs = [s.price for s in swings if s.kind == "high"]
    lows = [s.price for s in swings if s.kind == "low"]
    if len(highs) < 2 or len(lows) < 2:
        return RANGE
    if highs[-1] > highs[-2] and lows[-1] > lows[-2]:
        return RISE
    if highs[-1] < highs[-2] and lows[-1] < lows[-2]:
        return FALL
    return RANGE


def donchian(values: Sequence[float], lookback: int = 55) -> Tuple[float, float]:
    if lookback < 1:
        raise ValueError("lookback باید حداقل ۱ باشد")
    if len(values) < lookback:
        raise ValueError(f"برای دامنه {lookback} روزه داده کافی نیست")
    window = list(values[-lookback:])
    return max(window), min(window)


def range_breakout(values: Sequence[float], lookback: int = 55) -> str:
    """Compare latest value against channel prior to the latest bar."""
    if len(values) < lookback + 1:
        return INSIDE
    upper, lower = donchian(values[:-1], lookback)
    last = values[-1]
    if last > upper:
        return BREAK_UP
    if last < lower:
        return BREAK_DOWN
    return INSIDE


def true_ranges(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float]
) -> List[float]:
    if not (len(highs) == len(lows) == len(closes)):
        raise ValueError("سری‌های قیمت باید هم‌طول باشند")
    out: List[float] = []
    for i in range(1, len(closes)):
        out.append(
            max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i - 1]),
                abs(lows[i] - closes[i - 1]),
            )
        )
    return out


def atr(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], n: int = 14
) -> Optional[float]:
    if n < 1:
        raise ValueError("n باید حداقل ۱ باشد")
    trs = true_ranges(highs, lows, closes)
    if len(trs) < n:
        return None
    return sum(trs[-n:]) / n


def atr_pct(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    n: int = 14,
) -> Optional[float]:
    value = atr(highs, lows, closes, n)
    if value is None or not closes or closes[-1] <= 0:
        return None
    return (value / closes[-1]) * 100.0


def rsi(closes: Sequence[float], n: int = 14) -> Optional[float]:
    """Wilder's RSI with explicit handling of flat/all-up/all-down windows."""
    if n < 1:
        raise ValueError("n باید حداقل ۱ باشد")
    if len(closes) < n + 1:
        return None
    gains, losses = 0.0, 0.0
    for i in range(len(closes) - n, len(closes)):
        delta = closes[i] - closes[i - 1]
        if delta > 0:
            gains += delta
        elif delta < 0:
            losses -= delta
    if gains == 0.0 and losses == 0.0:
        return 50.0
    if losses == 0.0:
        return 100.0
    if gains == 0.0:
        return 0.0
    rs = (gains / n) / (losses / n)
    return 100.0 - 100.0 / (1.0 + rs)


def volume_profile(
    closes: Sequence[float],
    volumes: Sequence[float],
    bins: int = 24,
    value_area: float = 0.70,
) -> Dict[str, object]:
    """Point of control and value area for a given price/volume window."""
    if len(closes) != len(volumes):
        raise ValueError("قیمت و حجم باید هم‌طول باشند")
    if bins < 2:
        raise ValueError("bins باید حداقل ۲ باشد")
    if not (0.0 < value_area <= 1.0):
        raise ValueError("value_area باید در بازه (0, 1] باشد")
    if len(closes) < bins:
        return {"poc": None, "value_area": None, "bins": bins, "used": len(closes)}

    safe_vols = [max(0.0, float(v)) for v in volumes]
    if sum(safe_vols) <= 0.0:
        return {"poc": None, "value_area": None, "bins": bins, "used": len(closes)}

    lo, hi = min(closes), max(closes)
    if hi <= lo:
        return {
            "poc": float(lo),
            "value_area": (float(lo), float(hi)),
            "bins": bins,
            "used": len(closes),
            "coverage": 1.0,
        }

    width = (hi - lo) / bins
    buckets = [0.0] * bins
    for price, vol in zip(closes, safe_vols):
        idx = min(bins - 1, max(0, int((price - lo) / width)))
        buckets[idx] += vol

    poc_idx = max(range(bins), key=lambda i: buckets[i])
    poc = lo + (poc_idx + 0.5) * width

    total = sum(buckets)
    taken = buckets[poc_idx]
    low_i = high_i = poc_idx
    while (taken / total) < value_area and (low_i > 0 or high_i < bins - 1):
        below = buckets[low_i - 1] if low_i > 0 else -1.0
        above = buckets[high_i + 1] if high_i < bins - 1 else -1.0
        if above >= below and high_i < bins - 1:
            high_i += 1
            taken += buckets[high_i]
        elif low_i > 0:
            low_i -= 1
            taken += buckets[low_i]
        else:
            break

    return {
        "poc": float(poc),
        "value_area": (float(lo + low_i * width), float(lo + (high_i + 1) * width)),
        "bins": bins,
        "used": len(closes),
        "coverage": taken / total,
    }


def technical_read(
    symbol: str,
    bars: Sequence,
    k: int = 2,
    lookback: int = 55,
    rsi_n: int = 14,
    profile_window: int = 252,
) -> TechnicalRead:
    """One instrument's structural picture, with every limitation stated."""
    if not bars:
        return TechnicalRead(
            symbol,
            RANGE,
            INSIDE,
            None,
            None,
            None,
            None,
            None,
            warnings=["هیچ کندلی برای تحلیل نبود"],
        )

    closes = [float(b.close) for b in bars]
    highs = [float(b.high) for b in bars]
    lows = [float(b.low) for b in bars]
    volumes = [float(getattr(b, "volume", 0.0) or 0.0) for b in bars]

    warnings: List[str] = []
    reasons: List[str] = []

    structure = trend_structure(swing_points(closes, k))
    breakout = range_breakout(closes, lookback)
    if len(closes) < lookback + 1:
        warnings.append(f"تاریخچه کمتر از {lookback + 1} کندل: دامنه محاسبه نشد")
    if len(closes) < 30:
        warnings.append("تاریخچه کوتاه: ساختار سوئینگ قابل اتکا نیست")

    ap = atr_pct(highs, lows, closes)
    rs = rsi(closes, rsi_n)
    if ap is None:
        warnings.append("ATR محاسبه نشد (کندل کافی نبود)")
    if rs is None:
        warnings.append("RSI محاسبه نشد (کندل کافی نبود)")

    recent = slice(max(0, len(closes) - profile_window), len(closes))
    vp = volume_profile(closes[recent], volumes[recent])
    poc = vp.get("poc")
    area = vp.get("value_area")
    vs_poc: Optional[float] = None
    if isinstance(poc, (int, float)) and poc != 0:
        vs_poc = (closes[-1] / float(poc) - 1.0) * 100.0
        reasons.append(
            f"قیمت {vs_poc:+.1f}% نسبت به نقطه کنترل حجم "
            f"(پنجره {min(profile_window, len(closes))} کندل)"
        )
    else:
        warnings.append("پروفایل حجم محاسبه نشد (حجم یا تعداد کندل کافی نبود)")

    reasons.append(f"ساختار سوئینگ: {structure}")
    reasons.append(f"دامنه {lookback} روزه: {breakout}")
    if ap is not None:
        reasons.append(f"نوسان ATR {ap:.2f}% از قیمت؛ فاصله حد ضرر باید از این بزرگ‌تر باشد")
    if rs is not None:
        tag = "اشباع خرید" if rs >= 70 else "اشباع فروش" if rs <= 30 else "میانه"
        reasons.append(f"RSI {rs:.0f} ({tag})")

    if structure == RISE and breakout == BREAK_DOWN:
        warnings.append("تضاد: ساختار صعودی ولی شکست نزولی دامنه")
    if rs is not None and rs >= 70 and breakout == BREAK_UP:
        warnings.append("شکست صعودی در اشباع خرید: ریسک بازگشت به میانگین")

    return TechnicalRead(
        symbol,
        structure,
        breakout,
        ap,
        rs,
        float(poc) if isinstance(poc, (int, float)) else None,
        area if isinstance(area, tuple) and len(area) == 2 else None,
        vs_poc,
        reasons,
        warnings,
    )


def confirmation(read: TechnicalRead) -> str:
    """Three-state confirmation for the advisory report."""
    if any("تضاد" in w for w in read.warnings):
        return "متناقض"
    if read.structure == RISE and read.breakout in (BREAK_UP, INSIDE):
        return "هم‌جهت با روند"
    if read.structure == FALL and read.breakout == BREAK_DOWN:
        return "هم‌جهت با روند نزولی"
    return "بدون تأیید"

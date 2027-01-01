"""An illustrative position size for a Watt Street idea. Code only, no AI, and nothing is traded:
the report quotes this number so an idea's strength and riskiness are easy to picture.

  size = RISK_BUDGET_PCT x conviction x (TARGET_VOL / the stock's volatility)

so a jumpy stock gets a smaller size than a steady one. Capped at MAX_SIZE_PCT of a notional
$100,000 account, and zero below MIN_SIZE_PCT.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

RISK_BUDGET_PCT = 0.02
TARGET_VOL = 0.30  # roughly a typical large company's 1-year volatility
MAX_SIZE_PCT = 0.05
MIN_SIZE_PCT = 0.005
ACCOUNT_USD = 100_000.0


@dataclass(frozen=True)
class Size:
    conviction: float
    volatility: float | None
    size_pct: float
    size_usd: float
    price: float
    shares: int


def size_idea(score: float, price: float, volatility: float | None) -> Size:
    conviction = max(0.0, min(1.0, score))
    scale = max(0.25, min(2.5, TARGET_VOL / volatility)) if volatility and volatility > 0 else 1.0
    pct = RISK_BUDGET_PCT * conviction * scale
    pct = 0.0 if pct < MIN_SIZE_PCT else min(pct, MAX_SIZE_PCT)
    usd = pct * ACCOUNT_USD
    return Size(
        conviction=round(conviction, 4),
        volatility=round(volatility, 4) if volatility else None,
        size_pct=round(pct, 5),
        size_usd=round(usd, 2),
        price=price,
        shares=math.floor(usd / price) if price > 0 else 0,
    )


def as_fact(size: Size, ticker: str) -> dict[str, Any]:
    vol = (
        f"1-year volatility of {size.volatility * 100:.0f}%"
        if size.volatility
        else "no volatility figure yet (neutral)"
    )
    return {
        "type": "sizing",
        "text": (
            f"Illustrative size for {ticker}: {size.size_pct * 100:.2f}% of a notional ${ACCOUNT_USD:,.0f} account = "
            f"${size.size_usd:,.0f} ({size.shares} shares at ${size.price:,.2f}), from a conviction of "
            f"{size.conviction:.2f} and {vol}."
        ),
    }

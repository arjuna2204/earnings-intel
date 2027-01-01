"""How Watt Street's news would have traded (no AI, nothing is traded).

Each news item can carry `calls`: {ticker: "buy"} when it was good news for that stock, "sell" when it was
bad. This works out what following it would have done: in at the first market close on or after the day the
news was written (the scan runs before the market opens), held to the latest close, with dividends, next to
the S&P 500 over the same days. No trading costs, and a "sell" means betting against the stock.

Stocks loaded on the site use the saved prices. Others take one free Tiingo request each and only the result
is kept: saving a short price history would stop a later full load from fetching the older years.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from ei.db import Db
from ei.prices import PriceProvider

log = logging.getLogger(__name__)

CALLS = ("buy", "sell")


@dataclass(frozen=True)
class Bar:
    day: str
    close: float
    adj: float


def follow(call: str, written: str, bars: list[Bar], spy: dict[str, float]) -> dict[str, Any] | None:
    """Result of following one piece of news. None until there is a later close to compare with."""
    after = [b for b in bars if b.day >= written]
    if len(after) < 2 or after[0].adj <= 0:
        return None
    a, b = after[0], after[-1]
    move = b.adj / a.adj - 1
    s0, s1 = spy.get(a.day), spy.get(b.day)
    return {
        "call": call,
        "in_date": a.day,
        "in_price": round(a.close, 2),
        "last_date": b.day,
        "last_price": round(b.close, 2),
        "result": round(move if call == "buy" else -move, 4),
        "spy": round(s1 / s0 - 1, 4) if s0 and s1 else None,
    }


def _saved(db: Db, ticker: str, since: str) -> list[Bar]:
    rows = db.select_all(
        "prices",
        {"ticker": f"eq.{ticker}", "date": f"gte.{since}", "select": "date,close,adj_close", "order": "date"},
    )
    return [Bar(r["date"], float(r["close"]), float(r["adj_close"])) for r in rows]


def track(db: Db, provider: PriceProvider, today: date) -> dict[str, Any]:
    from ei.jobs import _price_quota_left

    items = db.select_all("watt_items", {"calls": "neq.{}", "select": "id,scan_date,calls,trades", "order": "id"})
    wanted: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        for t, call in it["calls"].items():
            if call in CALLS:
                wanted.setdefault(t, []).append(it)
    if not wanted:
        return {"items": 0, "updated": [], "waiting": []}

    first = min(str(it["scan_date"]) for it in items)
    spy = {b.day: b.adj for b in _saved(db, "SPY", first)}
    market = max(spy, default="")
    loaded = {c["ticker"] for c in db.select_all("companies", {"select": "ticker", "order": "cik"})}
    updated: list[str] = []
    waiting: list[str] = []
    changed: set[int] = set()
    limited = False
    for t, its in sorted(wanted.items()):
        if all((it["trades"].get(t) or {}).get("last_date", "") >= market for it in its):
            continue  # already at the market's latest close
        since = min(str(it["scan_date"]) for it in its)
        if t in loaded:
            bars = _saved(db, t, since)
        else:
            if limited or _price_quota_left(db, provider) <= 0:
                waiting.append(t)
                continue
            try:
                got = provider.daily(t, date.fromisoformat(since))
            except httpx.HTTPStatusError as exc:
                limited = exc.response.status_code == 429  # 50 an hour; the next 6-hourly run picks it up
                if not limited:
                    log.warning("no prices for %s: %s", t, exc.response.status_code)
                waiting.append(t)
                continue
            db.rpc("bump_api_usage", {"p_provider": provider.name, "p_day": str(today), "p_n": 1})
            bars = [Bar(str(b.day), b.close, b.adj_close) for b in got]
        for it in its:
            res = follow(it["calls"][t], str(it["scan_date"]), bars, spy)
            if res and res != it["trades"].get(t):
                it["trades"][t] = res
                changed.add(it["id"])
        (updated if bars else waiting).append(t)
    for it in items:
        if it["id"] in changed:
            db.update("watt_items", {"id": it["id"]}, {"trades": it["trades"]})
    return {"items": len(items), "updated": updated, "waiting": waiting}

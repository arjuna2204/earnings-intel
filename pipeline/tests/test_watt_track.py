"""Following the news: entry on the first close after it was written, buys, sells and price sources."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from ei import jobs
from ei.prices import PriceBar
from ei.watt_track import Bar, follow, track

BARS = [Bar("2026-10-02", 90, 90), Bar("2026-10-05", 100, 100), Bar("2026-10-06", 110, 110)]
SPY = {"2026-10-05": 500.0, "2026-10-06": 510.0}


def test_weekend_news_enters_at_the_next_close() -> None:
    r = follow("buy", "2026-10-03", BARS, SPY)
    assert r and (r["in_date"], r["in_price"], r["result"], r["spy"]) == ("2026-10-05", 100, 0.1, 0.02)


def test_sell_gains_when_the_stock_falls() -> None:
    r = follow("sell", "2026-10-05", BARS, SPY)
    assert r and r["result"] == -0.1


def test_dividends_count_but_shown_prices_are_real() -> None:
    r = follow("buy", "2026-10-05", [Bar("2026-10-05", 100, 95), Bar("2026-10-06", 100, 100)], SPY)
    assert r and r["last_price"] == 100 and r["result"] == 0.0526


def test_no_result_on_the_first_day() -> None:
    assert follow("buy", "2026-10-06", BARS, SPY) is None


class FakeDb:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items, self.writes = items, 0

    def select_all(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "watt_items":
            return self.items
        if table == "companies":
            return [{"ticker": "CEG"}]
        px = {"eq.SPY": SPY, "eq.CEG": {"2026-10-05": 200.0, "2026-10-06": 190.0}}[params["ticker"]]
        return [{"date": d, "close": p, "adj_close": p} for d, p in px.items()]

    def select(self, *_: Any) -> list[dict[str, Any]]:
        return []

    def rpc(self, *_: Any) -> None: ...

    def update(self, _t: str, _m: dict[str, Any], _v: dict[str, Any]) -> None:
        self.writes += 1


class FakePrices:
    name, daily_limit = "tiingo", 1000

    def __init__(self, status: int = 200) -> None:
        self.status, self.asked = status, []  # type: ignore[var-annotated]

    def daily(self, ticker: str, start: date, end: date | None = None) -> list[PriceBar]:
        self.asked.append(ticker)
        if self.status != 200:
            req = httpx.Request("GET", "https://x.test")
            raise httpx.HTTPStatusError("x", request=req, response=httpx.Response(self.status, request=req))
        return [PriceBar(date(2026, 10, 5), 50, 50, 1, 1.0), PriceBar(date(2026, 10, 6), 40, 40, 1, 1.0)]


def items() -> list[dict[str, Any]]:
    return [
        {"id": 1, "scan_date": "2026-10-05", "calls": {"CEG": "sell", "VST": "buy"}, "trades": {}},
        {"id": 2, "scan_date": "2026-10-05", "calls": {"OKLO": "sell"}, "trades": {}},
    ]


def test_loaded_stocks_use_saved_prices_and_a_second_run_asks_for_nothing(monkeypatch: Any) -> None:
    monkeypatch.setattr(jobs, "_price_quota_left", lambda *_: 100)
    db, px = FakeDb(items()), FakePrices()
    assert track(db, px, date(2026, 10, 7))["waiting"] == []  # type: ignore[arg-type]
    assert px.asked == ["OKLO", "VST"]
    assert db.items[0]["trades"]["CEG"]["result"] == 0.05 and db.items[0]["trades"]["VST"]["result"] == -0.2
    assert db.items[1]["trades"]["OKLO"]["result"] == 0.2
    track(db, px, date(2026, 10, 7))  # type: ignore[arg-type]
    assert len(px.asked) == 2 and db.writes == 2


def test_hourly_limit_stops_asking_and_keeps_the_rest(monkeypatch: Any) -> None:
    monkeypatch.setattr(jobs, "_price_quota_left", lambda *_: 100)
    db, px = FakeDb(items()), FakePrices(429)
    assert track(db, px, date(2026, 10, 7))["waiting"] == ["OKLO", "VST"]  # type: ignore[arg-type]
    assert px.asked == ["OKLO"] and "CEG" in db.items[0]["trades"]

"""Nightly prices: older days are re-adjusted after a dividend or split, still with one request a stock."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from ei import jobs
from ei.prices import PriceBar

TODAY = date(2027, 1, 5)


class FakeDb:
    def __init__(self, last: str | None) -> None:
        self.last = last
        self.saved: list[dict[str, Any]] = []
        self.first_load: list[dict[str, Any]] = []

    def select(self, table: str, _params: dict[str, str]) -> list[dict[str, Any]]:
        return [{"date": self.last}] if table == "prices" and self.last else []

    def rpc(self, fn: str, args: dict[str, Any]) -> float:
        if fn == "save_prices":
            self.saved = args["p_rows"]
        return 0.995

    def upsert(self, _table: str, rows: list[dict[str, Any]], on_conflict: str) -> int:
        self.first_load = rows
        return len(rows)


class FakePrices:
    name, daily_limit = "tiingo", 1000

    def __init__(self, *days: str) -> None:
        self.days, self.starts = days, list[date]()

    def daily(self, _ticker: str, start: date, _end: date | None = None) -> list[PriceBar]:
        self.starts.append(start)
        return [PriceBar(date.fromisoformat(d), 100, 99, 1) for d in self.days]


@pytest.fixture(autouse=True)
def _today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "_today_et", lambda: TODAY)


def test_recent_days_are_sent_again_and_only_new_ones_counted() -> None:
    db, px = FakeDb("2026-12-31"), FakePrices("2026-12-30", "2026-12-31", "2027-01-04")
    assert jobs.load_prices(db, px, "SPY") == (1, "ok")  # type: ignore[arg-type]
    assert px.starts == [TODAY - timedelta(days=jobs.PRICE_RECHECK_DAYS)]
    assert len(db.saved) == 3 and not db.first_load


def test_a_holiday_is_not_a_new_trading_day() -> None:
    db, px = FakeDb("2026-12-31"), FakePrices("2026-12-30", "2026-12-31")
    assert jobs.load_prices(db, px, "SPY") == (0, "no new prices")  # type: ignore[arg-type]


def test_a_long_gap_starts_at_the_last_saved_day() -> None:
    db, px = FakeDb("2026-03-02"), FakePrices("2026-03-02", "2027-01-04")
    jobs.load_prices(db, px, "SPY")  # type: ignore[arg-type]
    assert px.starts == [date(2026, 3, 2)]


def test_up_to_date_makes_no_request_unless_rechecking() -> None:
    db, px = FakeDb("2027-01-04"), FakePrices("2026-12-31", "2027-01-04")
    assert jobs.load_prices(db, px, "SPY") == (0, "up to date")  # type: ignore[arg-type]
    assert not px.starts
    assert jobs.load_prices(db, px, "SPY", recheck=True) == (0, "no new prices")  # type: ignore[arg-type]
    assert len(db.saved) == 2


def test_first_load_saves_everything() -> None:
    db, px = FakeDb(None), FakePrices("2026-12-31", "2027-01-04")
    assert jobs.load_prices(db, px, "SPY") == (2, "ok")  # type: ignore[arg-type]
    assert len(db.first_load) == 2 and not db.saved

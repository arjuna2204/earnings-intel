"""The nightly run: one bad field, a refusing site or a skipped step must not leave data quietly stale."""

from __future__ import annotations

import os
import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from ei import cli, dcf, earnings_calendar, lite, options
from ei.http import RefusalGuard
from ei.jobs import stalest_first

SETTINGS = SimpleNamespace(supabase_url="", supabase_secret_key="", alpha_vantage_api_key="", sec_user_agent="")
STEP = Path(__file__).parents[1] / "scripts" / "step.sh"


def test_calendar_rows_all_have_the_same_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[dict[str, Any]] = []

    class Db:
        def __init__(self, *_: Any) -> None: ...
        def select(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
            return [{"ticker": "OLD", "report_date": "2020-01-05", "last_report_date": None}]

        def delete_where(self, *_: Any) -> None: ...
        def upsert(self, table: str, rows: list[dict[str, Any]], on_conflict: str) -> int:
            saved.extend(rows)
            return len(rows)

    class Av:
        daily_limit = 25

        def __init__(self, *_: Any, **__: Any) -> None: ...
        def close(self) -> None: ...
        def earnings_calendar(self) -> list[dict[str, Any]]:
            base = {"report_date": "2099-01-20", "fiscal_date_ending": None, "eps_estimate": None}
            return [{"ticker": "OLD", **base}, {"ticker": "NEW", **base}]

    monkeypatch.setattr(earnings_calendar, "Db", Db)
    monkeypatch.setattr(earnings_calendar, "AlphaVantageProvider", Av)
    monkeypatch.setattr(earnings_calendar, "AvQuota", lambda *_: None)
    assert earnings_calendar.refresh(SETTINGS) == {"rows": 2}
    assert len({frozenset(r) for r in saved}) == 1
    assert {r["ticker"]: r["last_report_date"] for r in saved} == {"OLD": "2020-01-05", "NEW": None}


def test_dcf_is_stale_when_the_price_moved() -> None:
    today = date(2026, 12, 31)
    co = {"valuation": {"price": 101.5}}
    model = {"version": dcf.VERSION, "created_at": "2026-12-31", "price": "101.5"}
    assert not dcf.is_stale(model, co, today)
    assert dcf.is_stale(model | {"price": "99"}, co, today)  # even if it was made today
    assert dcf.is_stale(model | {"version": "old"}, co, today)
    assert dcf.is_stale(None, co, today)
    no_value = model | {"price": None}
    assert not dcf.is_stale(no_value, co, today)
    assert dcf.is_stale(no_value | {"created_at": "2026-12-30T00:00:00+00:00"}, co, today)


def test_prices_oldest_first() -> None:
    cos = [
        {"ticker": "AAPL", "valuation": {"price_date": "2026-12-30"}},
        {"ticker": "XLK", "valuation": None},
        {"ticker": "WMT", "valuation": {"price_date": "2026-12-23"}},
    ]
    assert stalest_first(cos, {"XLK"}) == ["WMT", "AAPL"]


def test_guard_needs_only_refusals() -> None:
    g = RefusalGuard(limit=2)
    g.saw(403)
    assert not g.refused
    g.saw(403)
    assert g.refused
    g.saw(200)  # some answers get through: the 403s are stocks without a page
    assert not g.refused


class OptionsDb:
    def __init__(self, *_: Any) -> None: ...
    def select(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "companies":
            if params["select"] == "sector_etf":
                return []
            return [{"cik": i, "ticker": f"T{i}"} for i in range(30)]
        return [{"date": "2026-12-30"}] if table == "prices" else []

    def select_all(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        return [{"cik": 0, "as_of": "2026-12-31T00:00:00+00:00"}, {"cik": 1, "as_of": "2026-12-30T00:00:00+00:00"}]


def test_options_stop_asking_a_site_that_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def refuse(_c: Any, url: str, **_: Any) -> httpx.Response:
        asked.append(url)
        return httpx.Response(403)

    monkeypatch.setattr(options, "Db", OptionsDb)
    monkeypatch.setattr(options, "get_with_retries", refuse)
    out = options.run_all(SETTINGS, stale_only=True)
    assert len(asked) == 8
    assert "T0" not in out and "T1" in out  # T0 was already read since the latest trading day
    assert set(out.values()) == {options.REFUSED}


def test_lite_prices_stop_asking_a_site_that_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def refuse(_c: Any, url: str, **_: Any) -> httpx.Response:
        asked.append(url)
        return httpx.Response(403)

    monkeypatch.setattr(lite, "get_with_retries", refuse)
    c = lite.Cboe()
    assert all(c.quote(f"T{i}") is None for i in range(30)) and c.history("T1") == []
    assert c.guard.refused and len(asked) == 8


def test_all_failed() -> None:
    broken: dict[str, Any] = {f"T{i}": "error: x" for i in range(5)} | {"B": {"status": "error"}}
    assert cli._all_failed(broken)
    assert not cli._all_failed(broken | {"B": {"status": "ok"}})
    assert not cli._all_failed({"A": "error: x"})  # one company's odd data
    assert not cli._all_failed({})


@pytest.mark.parametrize(
    ("code", "recorded", "level"), [(0, False, ""), (1, True, "::error::"), (124, False, "::warning::")]
)
def test_step_records_failures_and_carries_on(tmp_path: Path, code: int, recorded: bool, level: str) -> None:
    res = subprocess.run(
        ["bash", str(STEP), "prices failed", "bash", "-c", f"exit {code}"],
        env={**os.environ, "RUNNER_TEMP": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0 and level in res.stdout
    assert (tmp_path / "failed-steps").exists() is recorded

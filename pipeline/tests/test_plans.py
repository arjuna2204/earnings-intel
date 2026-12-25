"""Buy plans: buy-zone and decision-day alerts, sizing, and the phone push."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from ei import plans


class FakeDb:
    def __init__(
        self, plans_: list[dict[str, Any]], prices: dict[str, float], topic: str | None = "ei-plans-test"
    ) -> None:
        self.plans = plans_
        self.prices = prices
        self.topic = topic
        self.alerts: list[dict[str, Any]] = []

    def select(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "plan_settings":
            return [{"ntfy_topic": self.topic}]
        if table == "buy_plans":
            want = params["status"][4:-1].split(",")
            return [p for p in self.plans if p["status"] in want]
        if table == "prices":
            t = params["ticker"][3:]
            return [{"date": "2027-01-15", "close": self.prices[t]}] if t in self.prices else []
        return []

    def update(self, table: str, match: dict[str, Any], values: dict[str, Any]) -> None:
        for p in self.plans:
            if p["id"] == match["id"]:
                p.update(values)

    def insert(self, table: str, row: dict[str, Any], returning: bool = True) -> None:
        self.alerts.append(row)


def plan(**kw: Any) -> dict[str, Any]:
    base = {
        "id": 1,
        "ticker": "ACME",
        "created_at": "2026-12-28T15:00:00Z",
        "hype_price": 100.0,
        "dip_pct": 5,
        "deadline": "2027-02-08",
        "amount_usd": 1000,
        "split": "half",
        "status": "watching",
        "zone_hit_on": None,
        "zone_hit_price": None,
        "deadline_alerted_on": None,
        "high_price": None,
    }
    return base | kw


def pusher(sent: list[httpx.Request]) -> httpx.Client:
    def handle(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(200)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_zone_alert_once_with_sizing() -> None:
    sent: list[httpx.Request] = []
    db = FakeDb([plan()], {"ACME": 94.5})
    out = plans.check(db, date(2027, 1, 15), pusher(sent))  # type: ignore[arg-type]
    assert out["zone"] == ["ACME"] and db.plans[0]["status"] == "in_zone"
    assert db.plans[0]["zone_hit_price"] == 94.5
    assert len(sent) == 1 and sent[0].headers["Title"] == "ACME hit your buy zone"
    body = sent[0].content.decode()
    assert "second half, $500 (about 5 shares)" in body and "Decide by Feb 8" in body
    assert sent[0].headers["Click"].endswith("/c/ACME") and db.alerts[0]["pushed"] is True
    # the next night: still in the zone, no second alert
    plans.check(db, date(2027, 1, 16), pusher(sent))  # type: ignore[arg-type]
    assert len(sent) == 1


def test_no_alert_above_zone_but_tracks_high() -> None:
    sent: list[httpx.Request] = []
    db = FakeDb([plan()], {"ACME": 112.0})
    out = plans.check(db, date(2027, 1, 15), pusher(sent))  # type: ignore[arg-type]
    assert not out["zone"] and not sent and db.plans[0]["high_price"] == 112.0 and db.plans[0]["status"] == "watching"


def test_deadline_without_dip() -> None:
    sent: list[httpx.Request] = []
    db = FakeDb([plan(deadline="2027-01-15")], {"ACME": 108.0})
    out = plans.check(db, date(2027, 1, 15), pusher(sent))  # type: ignore[arg-type]
    assert out["deadline"] == ["ACME"] and db.plans[0]["status"] == "deadline"
    body = sent[0].content.decode()
    assert sent[0].headers["Title"] == "Decision day for ACME"
    assert "never dipped 5%" in body and "up 8.0%" in body and "$500" in body
    plans.check(db, date(2027, 1, 16), pusher(sent))  # type: ignore[arg-type]
    assert len(sent) == 1  # deadline plans stay open for the site, but alert only once


def test_deadline_after_zone_mentions_zone_day() -> None:
    sent: list[httpx.Request] = []
    db = FakeDb(
        [plan(status="in_zone", zone_hit_on="2027-01-05", zone_hit_price=94.0, deadline="2027-01-15")], {"ACME": 97.0}
    )
    plans.check(db, date(2027, 1, 15), pusher(sent))  # type: ignore[arg-type]
    body = sent[0].content.decode()
    assert "reached your buy zone on Jan 5 at $94.00" in body and "mark it bought" in body


def test_all_at_once_and_no_amount() -> None:
    assert plans.size_line(plan(split="all"), 250.0) == "Your plan: buy $1,000 (about 4 shares)."
    assert plans.size_line(plan(amount_usd=None), 250.0) == "Your plan: buy now."
    assert "fractional" in plans.size_line(plan(amount_usd=100, split="all"), 400.0)


def test_alert_kept_when_push_unavailable() -> None:
    db = FakeDb([plan()], {"ACME": 90.0}, topic=None)
    plans.check(db, date(2027, 1, 15))  # type: ignore[arg-type]
    assert db.alerts[0]["kind"] == "zone" and db.alerts[0]["pushed"] is False


def test_missing_price_is_skipped() -> None:
    db = FakeDb([plan()], {})
    out = plans.check(db, date(2027, 1, 15))  # type: ignore[arg-type]
    assert out["no_price"] == ["ACME"] and not db.alerts


def test_closed_plans_keep_price_fresh() -> None:
    db = FakeDb([plan(status="bought", closed_on="2027-01-02", last_price=90.0)], {"ACME": 120.0})
    out = plans.check(db, date(2027, 1, 15))  # type: ignore[arg-type]
    assert out["checked"] == 0 and db.plans[0]["last_price"] == 120.0 and not db.alerts

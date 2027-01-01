"""Watt Street desk: stance, comparable companies, scoring rules and the facts a report may cite."""

from __future__ import annotations

from datetime import date
from typing import Any

from ei import watt
from ei.filings.brief import verify_claims
from ei.sizing import size_idea

TODAY = date(2027, 1, 4)


class FakeDb:
    def __init__(self, **tables: list[dict[str, Any]]) -> None:
        self.t = tables

    def select(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        return self.t.get(table, [])

    select_all = select

    def insert(self, table: str, row: dict[str, Any], returning: bool = True) -> None:
        self.t.setdefault(table, []).append({"id": 100 + len(self.t.get(table, [])), "status": "candidate", **row})

    def update(self, table: str, match: dict[str, Any], values: dict[str, Any]) -> None:
        for r in self.t[table]:
            if all(r.get(k) == v for k, v in match.items()):
                r.update(values)


def co(cik: int, ticker: str, pe: float | None, sic: str = "4911") -> dict[str, Any]:
    return {"cik": cik, "ticker": ticker, "sic": sic, "valuation": {"pe_fwd_ntm": pe}}


def item(id_: int, theme: str, *tickers: str) -> dict[str, Any]:
    return {"id": id_, "scan_date": "2027-01-04", "theme": theme, "tickers": list(tickers), "not_scored": {}}


def desk(*items: dict[str, Any], ceg: float | None = 15.0, theses: list[dict[str, Any]] | None = None) -> FakeDb:
    companies = [co(1, "CEG", ceg), co(2, "DUK", 18.0, "4931"), co(3, "SO", 20.0), co(4, "NEE", 22.0)]
    companies.append(co(5, "WM", 90.0, "4953"))  # a trash hauler: same sector, not comparable
    return FakeDb(watt_items=list(items), companies=companies, theses=theses or [])


def test_stance() -> None:
    assert watt.stance("Nuclear fleet operators", "CEG") == "bullish"
    assert watt.stance("SMR skepticism", "CEG") == "skeptical"
    both = "nuclear fleet operators vs. SMR hype"
    assert watt.stance(both, "CEG") == "bullish" and watt.stance(both, "OKLO") == "skeptical"
    assert watt.stance("Offshore wind", "CEG") == "neutral"


def test_cheap_on_a_bullish_theme_is_a_long_idea() -> None:
    db = desk(item(1, "PJM capacity", "ceg"))
    assert watt.score(db, TODAY)["ideas"] == {"CEG": "long"}  # type: ignore[arg-type]
    t = db.t["theses"][0]
    assert t["peers"] == ["DUK", "NEE", "SO"] and t["peer_median"] == 20.0 and t["score"] == 0.25


def test_expensive_on_a_bullish_theme_is_avoid_with_no_size() -> None:
    db = desk(item(1, "PJM capacity", "CEG"), ceg=30.0)
    watt.score(db, TODAY)  # type: ignore[arg-type]
    t = db.t["theses"][0]
    assert t["direction"] == "avoid" and t["score"] == 0
    assert size_idea(t["score"], 50.0, 0.3).shares == 0


def test_expensive_on_a_skeptical_theme_is_a_short_idea() -> None:
    db = desk(item(1, "SMR hype", "CEG"), ceg=30.0)
    assert watt.score(db, TODAY)["ideas"] == {"CEG": "short"}  # type: ignore[arg-type]


def test_scoring_twice_keeps_one_idea_and_never_touches_a_reviewed_one() -> None:
    db = desk(item(1, "PJM capacity", "CEG"))
    watt.score(db, TODAY)  # type: ignore[arg-type]
    watt.score(db, TODAY)  # type: ignore[arg-type]
    assert len(db.t["theses"]) == 1
    db.t["theses"][0]["status"] = "approved"
    before = dict(db.t["theses"][0])
    db.t["companies"][0]["valuation"]["pe_fwd_ntm"] = 40.0
    watt.score(db, TODAY)  # type: ignore[arg-type]
    assert db.t["theses"] == [before]  # same news: no second idea, no change
    db.t["watt_items"].append(item(2, "PJM capacity", "CEG"))
    watt.score(db, TODAY)  # type: ignore[arg-type]
    assert [t["status"] for t in db.t["theses"]] == ["approved", "candidate"]
    assert db.t["theses"][1]["watt_item_ids"] == [2]


def test_idea_expires_when_its_news_is_old() -> None:
    db = desk(theses=[{"id": 9, "ticker": "CEG", "status": "candidate", "watt_item_ids": [1]}])
    watt.score(db, TODAY)  # type: ignore[arg-type]
    assert db.t["theses"][0]["status"] == "expired"


def test_reasons_when_a_stock_cannot_be_scored() -> None:
    db = desk(item(1, "PJM capacity", "VST", "CEG", "WM"), item(2, "Offshore wind", "DUK"), ceg=None)
    watt.score(db, TODAY)  # type: ignore[arg-type]
    assert db.t["watt_items"][0]["not_scored"] == {
        "VST": "Not loaded on the site yet",
        "CEG": "No earnings to value it on",
        "WM": "Fewer than 3 comparable companies are loaded",
    }
    assert db.t["watt_items"][1]["not_scored"] == {"DUK": "Watt Street has no set view on this theme"}


def test_report_facts(monkeypatch: Any) -> None:
    monkeypatch.setattr(watt, "latest_price", lambda *_: (50.0, "2027-01-04"))
    db = FakeDb(
        watt_items=[item(1, "PJM capacity", "CEG") | {"summary": "Prices rose.", "source_url": "https://x.org/2026"}],
        debt_profile=[{"result": {"avg_rate": 0.045}}],
        risk_stats=[{"result": {"beta": {"y1": 1.1}, "volatility": {"y1": 0.3}}}],
        dcf_models=[{"status": "ok", "result": {"per_share": 40.0, "upside": -0.2}}],
        quality_flags=[],
    )
    idea = {"ticker": "CEG", "cik": 1, "watt_item_ids": [1], "direction": "long", "score": "0.4", "rationale": "Cheap."}
    facts, size = watt.report_facts(db, idea)  # type: ignore[arg-type]
    assert "long" in facts["T1"]["text"]
    assert "4.5%" in facts["B1"]["text"]
    assert "20% below" in facts["D1"]["text"]
    assert "2026" not in facts["W1"]["text"]  # the link isn't a source of numbers
    assert size["shares"] == 16 and "16 shares" in facts["S1"]["text"]
    raw = {"claims": [{"section": "bottom_line", "text": "Buy 17 shares.", "refs": ["S1"]}]}
    assert verify_claims(raw, facts)[0] == []
    db.t["quality_flags"] = [{"check": "dcf", "severity": "hide", "message": "DCF held back."}]
    assert "D1" not in watt.report_facts(db, idea)[0]  # type: ignore[arg-type]

from __future__ import annotations

from datetime import date, timedelta

import pytest

from ei.calls.compare import compare_guidance, compare_topics, price_reaction
from ei.calls.mentions import about, topic_chunks
from ei.embed import OverlapEmbedder, greedy_match
from ei.transcripts import Turn


def g(
    metric: str,
    period: str,
    low: float | None = None,
    high: float | None = None,
    point: float | None = None,
    unit: str = "%",
    withdrawn: bool = False,
) -> dict[str, object]:
    return {
        "metric": metric,
        "period": period,
        "low": low,
        "high": high,
        "point": point,
        "unit": unit,
        "qualitative": None,
        "withdrawn": withdrawn,
        "quote": "q",
        "turn": 0,
    }


def test_guidance_labels() -> None:
    earlier = [
        g("Gross margin", "next quarter", 45, 46),
        g("Revenue growth", "next quarter", point=5, unit="% growth y/y"),
        g("Operating expenses", "next quarter", 14.2, 14.4, unit="USD billions"),
        g("Tax rate", "next quarter", point=16),
        g("Buybacks", "full year", point=90, unit="USD billions"),
    ]
    later = [
        g("Gross margin", "next quarter", 46, 47),  # raised
        g("Revenue growth", "next quarter", point=3, unit="% growth y/y"),  # lowered
        g("Operating expenses", "next quarter", 14.25, 14.35, unit="USD billions"),  # same midpoint -> maintained
        g("Tax rate", "next quarter", point=16, unit="USD billions"),  # unit mismatch
        g("Capex", "full year", point=12, unit="USD billions"),  # new
    ]
    rows = {r["metric"]: r for r in compare_guidance(earlier, later)}
    assert rows["Gross margin"]["change"] == "raised"
    assert rows["Gross margin"]["delta"] == pytest.approx(1.0)
    assert rows["Revenue growth"]["change"] == "lowered"
    assert rows["Operating expenses"]["change"] == "maintained"
    assert rows["Tax rate"]["change"] == "changed basis"
    assert rows["Capex"]["change"] == "new"
    assert rows["Buybacks"]["change"] == "not repeated"  # silently dropped, not explicitly withdrawn


def test_guidance_explicitly_withdrawn_and_horizon_mismatch() -> None:
    earlier = [g("Revenue", "full year 2025", point=100, unit="USD billions")]
    later = [
        g("Revenue", "full year 2026", withdrawn=True, unit="USD billions"),
        g("Revenue", "next quarter", point=30, unit="USD billions"),
    ]
    rows = compare_guidance(earlier, later)
    changes = sorted(r["change"] for r in rows)
    assert "withdrawn" in changes and "new" in changes  # quarterly guide is not compared to the annual one


def call(*said: tuple[str, str]) -> tuple[list[Turn], list[dict[str, object]]]:
    turns = [Turn(role.title(), "", text) for role, text in said]
    return turns, [{"i": i, "speaker": r.title(), "role": r, "section": "qa"} for i, (r, _) in enumerate(said)]


def topic(label: str, summary: str = "", turn: int = 0) -> dict[str, object]:
    return {"label": label, "summary": summary, "quote": "q", "turn": turn, "turns": [turn]}


FILLER = " ".join(["Thank you all for joining us today on this call."] * 12)


def test_topics_new_and_dropped_only_when_never_mentioned() -> None:
    a = call(("ceo", f"{FILLER} Tariffs cost us $800 million."), ("cfo", "Mac revenue was $8.7 billion."))
    b = call(("ceo", f"{FILLER} Robotics is our next chapter."), ("cfo", "Mac revenue was $10.8 billion, up 24%."))
    rows = {
        r["label"]: r
        for r in compare_topics(
            [topic("Tariffs"), topic("Mac and product lineup")], [topic("Robotics")], a, b, OverlapEmbedder(), "Apple"
        )
    }
    assert rows["Robotics"]["change"] == "new" and rows["Robotics"]["earlier"] is None
    assert rows["Tariffs"]["change"] == "dropped" and rows["Tariffs"]["later"] is None
    # The AI left Mac off the later call's list, but the call did discuss it: not "dropped".
    mac = rows["Mac and product lineup"]
    assert mac["change"] == "steady"
    assert mac["later"]["quote"] == "Mac revenue was $10.8 billion, up 24%."
    assert mac["later"]["mention_only"] and mac["later"]["turn"] == 1 and mac["later"]["speaker"] == "Cfo"


def test_airtime_counts_sentences_not_whole_speeches() -> None:
    # One long speech touches on both topics each time; only the sentences about each one count.
    a = call(("ceo", f"{FILLER} China grew. " + "Siri got better this year for everyone. " * 2))
    b = call(("ceo", f"{FILLER} China grew. " + "Siri got better this year for everyone. " * 9))
    ts = [topic("China performance"), topic("Siri features")]
    rows = {r["label"]: r for r in compare_topics(ts, ts, a, b, OverlapEmbedder())}
    assert rows["China performance"]["change"] == "steady" and rows["China performance"]["share_b"] < 0.03
    assert rows["Siri features"]["change"] == "expanded"
    back = {r["label"]: r for r in compare_topics(ts, ts, b, a, OverlapEmbedder())}
    assert back["Siri features"]["change"] == "reduced"


def test_operator_words_are_ignored_and_empty_topics_are_fine() -> None:
    a = call(("operator", "Our next question is about tariffs."), ("ceo", FILLER))
    b = call(("ceo", f"{FILLER} Tariffs hurt."))
    rows = compare_topics([], [topic("Tariffs")], a, b, OverlapEmbedder())
    assert [r["change"] for r in rows] == ["new"]
    assert compare_topics([], [], a, b, OverlapEmbedder()) == []


def test_topic_words() -> None:
    assert topic_chunks("Memory costs and gross margin") == [("memory",), ("gross", "margin")]
    assert topic_chunks("Apple Services growth", "Apple Inc.") == [("services",)]
    assert topic_chunks("Product launches") == []
    chunks = topic_chunks("Supply constraints")
    said = [(0, "We are supply constrained."), (0, "Supply is fine."), (0, "Macro is weak.")]
    assert about(chunks, said) == said[:1]
    assert about(chunks, said, loose=True) == said[:2]
    assert about(topic_chunks("Mac"), said) == []  # short words match exactly: "Macro" is not "Mac"


def test_greedy_match_is_one_to_one() -> None:
    assert greedy_match([[0.9, 0.8], [0.85, 0.1]], 0.5) == [(0, 0, 0.9)]


def _series(start: date, closes: list[float]) -> list[tuple[date, float]]:
    out, d = [], start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d, c))
        d += timedelta(days=1)
    return out


def test_price_reaction_after_close_and_before_open() -> None:
    px = _series(date(2026, 1, 26), [100, 100, 100, 110, 111, 112, 113, 114, 115])  # Mon..
    etf = _series(date(2026, 1, 26), [50, 50, 50, 51, 51, 51, 51, 51, 51])
    # Reported Wed 2026-01-28 after close: base = Wed close (100), next day 110 -> +10%.
    r = price_reaction(date(2026, 1, 28), "post-market", px, etf)
    assert r is not None and r["r1"] == pytest.approx(0.10) and r["excess_r1"] == pytest.approx(0.10 - 0.02)
    assert r["r5"] == pytest.approx(114 / 100 - 1)  # 5 trading days after Wed close = next Wed
    # Reported Thu before the open: base = Wed close too.
    r2 = price_reaction(date(2026, 1, 29), "pre-market", px, etf)
    assert r2 is not None and r2["base_date"] == "2026-01-28"


def test_units_on_a_common_scale() -> None:
    earlier = [g("Other income", "next quarter", point=150, unit="USD millions")]
    later = [g("Other income", "next quarter", point=0.3, unit="USD billions")]
    row = compare_guidance(earlier, later)[0]
    assert row["change"] == "raised"
    assert row["delta"] == pytest.approx(0.15)  # in the later item's unit (USD billions)


def test_metrics_with_incompatible_units_are_not_paired() -> None:
    earlier = [g("iPhone revenue growth", "next quarter", point=10, unit="% growth y/y")]
    later = [g("Operating expenses", "next quarter", 20.4, 20.8, unit="USD billions")]
    changes = sorted(r["change"] for r in compare_guidance(earlier, later))
    assert changes == ["new", "not repeated"]

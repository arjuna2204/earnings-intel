"""Brief and cases written in one call: each part is checked against the facts it may use."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ei.ai import AiResult
from ei.filings import brief


class FakeAi:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.calls: list[dict[str, Any]] = []

    def json_call(self, **kw: Any) -> AiResult:
        self.calls.append(kw)
        return AiResult(data=self.data, cost=Decimal("0.02"), usage=None)  # type: ignore[arg-type]


BRIEF_FACTS = {
    "X1": {"text": "Revenue $10.0B in Q3 vs $9.0B a year earlier (+11.1%)"},
    "C1": {"text": "CEO: demand is accelerating", "quote": "demand is accelerating"},
}
ALL_FACTS = {
    "V1": {"type": "scenario_bear", "case": "bear", "text": "Bear scenario value: $80.00 (−20.0% vs. today's price)"},
    "V2": {"type": "scenario_bull", "case": "bull", "text": "Bull scenario value: $130.00 (+30.0% vs. today's price)"},
    **BRIEF_FACTS,
    "P1": {"text": "Gross margin 45% vs peer median 38%"},
}


def test_one_call_two_checked_parts() -> None:
    ai = FakeAi(
        {
            "claims": [
                {"section": "headline", "text": "Revenue rose 11.1% to $10.0B.", "refs": ["X1"]},
                {"section": "results", "text": "Margins beat peers at 45%.", "refs": ["P1"]},  # brief may not use P
                {"section": "results", "text": "Revenue hit $12B.", "refs": ["X1"]},  # number not in fact
            ],
            "cases": [
                {"section": "bear", "text": "The bear case is worth $80.00, 20.0% below today.", "refs": ["X1"]},
                {"section": "bull", "text": "The bull case is worth $130.00, 30.0% above today.", "refs": ["V2"]},
                {"section": "watch", "text": "Watch whether the 45% gross margin holds.", "refs": ["P1"]},
            ],
        }
    )
    out = brief.write_brief_and_cases(ai, BRIEF_FACTS, ALL_FACTS, "Acme", "FY2025Q3", "FY2026Q3", 1)  # type: ignore[arg-type]
    assert len(ai.calls) == 1 and ai.calls[0]["purpose"] == "brief+cases:FY2025Q3-FY2026Q3"
    assert "[V1]" in ai.calls[0]["user"] and "[P1]" in ai.calls[0]["user"]
    b, c = out["brief"], out["cases"]
    assert [x["text"] for x in b["claims"]] == ["Revenue rose 11.1% to $10.0B."]
    assert {d["reason"].split(" ")[0] for d in b["dropped"]} == {"unknown", "number(s)"}
    assert b["cost_usd"] == 0.02 and c["cost_usd"] == 0.0
    # bear thesis cited the wrong fact: $80.00 isn't in X1, so it's dropped; bull and watch are kept
    assert [x["section"] for x in c["claims"]] == ["bull", "watch"]
    assert c["claims"][0]["refs"] == ["V2"]


def test_case_thesis_gets_its_scenario_fact() -> None:
    ai = FakeAi(
        {
            "claims": [],
            "cases": [{"section": "bull", "text": "Revenue grew to $10.0B, the bull case.", "refs": ["X1"]}],
        }
    )
    out = brief.write_brief_and_cases(ai, BRIEF_FACTS, ALL_FACTS, "Acme", "a", "b", 1)  # type: ignore[arg-type]
    assert out["cases"]["claims"][0]["refs"] == ["V2", "X1"]

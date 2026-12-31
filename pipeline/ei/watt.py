"""Watt Street desk (anyone can read it at /watt; only the owner can approve or reject): turns the daily energy-research scan into scored stock ideas.

The scan (a scheduled Claude task) stores its news items in `watt_items`. Every night, for each stock
those items mention:
  1. Take its valuation multiple and the median of comparable companies: its saved peer comparison if
     recent, otherwise the loaded companies in the same line of business (free, no AI).
  2. Read it with the theme's stance. A theme Watt Street is bullish on + cheap = a long idea; a theme it
     is skeptical of + expensive = a short idea; anything else is 'avoid' (nothing to do).
  3. Save it as a candidate for the owner to approve or reject. A reviewed idea is never changed.

A stock that can't be scored gets a plain reason on the item, so nothing disappears silently.
Approving an idea writes one cited report (AI, about 2-4 cents). Nothing here places a trade.
"""

from __future__ import annotations

import logging
import re
import statistics
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from ei.ai import AiClient, load_prompt
from ei.db import Db
from ei.filings.brief import verify_claims
from ei.jobs import latest_price
from ei.sizing import as_fact, size_idea

log = logging.getLogger(__name__)

Direction = Literal["long", "short", "avoid"]
Stance = Literal["bullish", "skeptical", "neutral"]

LOOKBACK_DAYS = 7  # news stays in play for a week, so items that arrive after a run still count
PEERS_MAX_AGE_DAYS = 30
MIN_PEERS = 3
MIN_GAP = 0.05  # closer than 5% to the peer median is not a gap

# The first multiple the stock and enough peers both have; lower is cheaper for all of them.
METRICS = {"pe_fwd_ntm": "forward P/E", "pe_adj_ltm": "P/E (last 12 months)", "ev_ebitda": "EV/EBITDA"}

BULLISH = re.compile(
    r"nuclear fleet|hydro|haleu|uranium|enrichment|pjm|capacity market|data cent(er|re)|power demand|grid", re.I
)
SKEPTICAL = re.compile(r"\bsmrs?\b|small modular|early-stage nuclear|nuclear hype", re.I)
# Themes often name both sides ("fleet operators vs. SMR hype"); the doubt is about these companies.
SMR_COMPANIES = {"OKLO", "SMR", "NNE"}


def stance(theme: str, ticker: str) -> Stance:
    bull, skeptic = bool(BULLISH.search(theme)), bool(SKEPTICAL.search(theme))
    if skeptic and (not bull or ticker in SMR_COMPANIES):
        return "skeptical"
    return "bullish" if bull else "neutral"


def business(sic: str | None) -> str | None:
    """Line of business from the SEC industry code. Electric utilities sit under two codes; the wider
    'utilities' sector also holds trash haulers and pipelines, which would skew the comparison."""
    if not sic:
        return None
    return "electric" if sic[:3] in ("491", "493") else sic[:3]


@dataclass(frozen=True)
class Comparison:
    metric: str
    value: float
    median: float
    peers: list[str]


def compare(target: dict[str, Any], peers: dict[str, dict[str, Any]]) -> Comparison | None:
    """target and peers map metric names to multiples. Needs MIN_PEERS peers with the same multiple."""
    for metric in METRICS:
        value = target.get(metric)
        have = {t: float(m[metric]) for t, m in peers.items() if m.get(metric) and float(m[metric]) > 0}
        if value and float(value) > 0 and len(have) >= MIN_PEERS:
            return Comparison(metric, float(value), statistics.median(have.values()), sorted(have))
    return None


def judge(ticker: str, view: Stance, c: Comparison) -> tuple[Direction, float, str]:
    """(direction, strength 0-1, plain-words reason)."""
    gap = max(-1.0, min(1.0, (c.median - c.value) / c.median))  # positive = cheaper than peers
    direction: Direction = "avoid"
    if view == "bullish" and gap > MIN_GAP:
        direction = "long"
    elif view == "skeptical" and gap < -MIN_GAP:
        direction = "short"
    size = f"{abs(gap) * 100:.0f}%"
    where = f"{size} below" if gap > 0 else f"{size} above" if gap < 0 else "in line with"
    text = (
        f"{ticker} trades at {c.value:.1f}x {METRICS[c.metric]}, {where} the {c.median:.1f}x median of "
        f"{len(c.peers)} comparable companies ({', '.join(c.peers)}). Watt Street is {view} on the theme."
    )
    return direction, round(abs(gap), 4) if direction != "avoid" else 0.0, text


def _comparison(db: Db, company: dict[str, Any], companies: list[dict[str, Any]], today: date) -> Comparison | None:
    cutoff = (today - timedelta(days=PEERS_MAX_AGE_DAYS)).isoformat()
    saved = db.select(
        "peer_comparisons", {"cik": f"eq.{company['cik']}", "created_at": f"gte.{cutoff}", "select": "result"}
    )
    if saved:
        rows = {r["ticker"]: r["m"] for r in saved[0]["result"].get("rows", [])}
        target = rows.pop(company["ticker"], None)
        found = compare(target, rows) if target else None
        if found:
            return found
    line = business(company.get("sic"))
    same = {
        c["ticker"]: c.get("valuation") or {}
        for c in companies
        if line and c["cik"] != company["cik"] and business(c.get("sic")) == line
    }
    return compare(company.get("valuation") or {}, same)


def _why_not(company: dict[str, Any] | None, view: Stance) -> str:
    if view == "neutral":
        return "Watt Street has no set view on this theme"
    if company is None:
        return "Not loaded on the site yet"
    v = company.get("valuation") or {}
    if not any(v.get(m) and float(v[m]) > 0 for m in METRICS):
        return "No earnings to value it on"
    return f"Fewer than {MIN_PEERS} comparable companies are loaded"


def score(db: Db, today: date) -> dict[str, Any]:
    """Score every stock mentioned in the past week. Returns counts for the run log."""
    since = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
    items = db.select_all(
        "watt_items", {"scan_date": f"gte.{since}", "select": "id,scan_date,theme,tickers,not_scored", "order": "id"}
    )
    companies = db.select_all("companies", {"select": "cik,ticker,sic,valuation", "order": "cik"})
    by_ticker = {c["ticker"]: c for c in companies}
    theses = db.select_all("theses", {"select": "id,ticker,status,watt_item_ids", "order": "id"})
    open_ideas = {t["ticker"]: t["id"] for t in theses if t["status"] == "candidate"}
    # news already behind a reviewed idea doesn't bring that idea back; only fresh news does
    used = {(t["ticker"], i) for t in theses if t["status"] in ("approved", "rejected") for i in t["watt_item_ids"]}

    mentions: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        for t in dict.fromkeys(str(x).strip().upper() for x in it["tickers"]):
            if t and (t, it["id"]) not in used:
                mentions.setdefault(t, []).append(it)

    reasons: dict[int, dict[str, str]] = {it["id"]: {} for it in items}
    now = datetime.now(UTC).isoformat()
    ideas: dict[str, str] = {}
    for ticker, its in mentions.items():
        views = [stance(it["theme"], ticker) for it in its]
        view: Stance = "skeptical" if "skeptical" in views else "bullish" if "bullish" in views else "neutral"
        company = by_ticker.get(ticker)
        found = _comparison(db, company, companies, today) if company and view != "neutral" else None
        if company is None or found is None:
            for it in its:
                reasons[it["id"]][ticker] = _why_not(company, view)
            continue
        direction, strength, text = judge(ticker, view, found)
        row = {
            "scan_date": max(str(it["scan_date"]) for it in its),
            "ticker": ticker,
            "cik": company["cik"],
            "watt_item_ids": [it["id"] for it in its],
            "direction": direction,
            "valuation_metric": found.metric,
            "valuation_value": found.value,
            "peer_median": found.median,
            "peers": found.peers,
            "score": strength,
            "rationale": text,
            "updated_at": now,
        }
        if ticker in open_ideas:
            # matched on status too: if the owner reviews it this very moment, their version stands
            db.update("theses", {"id": open_ideas[ticker], "status": "candidate"}, row)
        else:
            db.insert("theses", row, returning=False)
        ideas[ticker] = direction
    for ticker, id_ in open_ideas.items():
        if ticker not in ideas:  # its news is over a week old, or it can't be valued any more
            db.update("theses", {"id": id_, "status": "candidate"}, {"status": "expired", "updated_at": now})
    for it in items:
        if (it.get("not_scored") or {}) != reasons[it["id"]]:
            db.update("watt_items", {"id": it["id"]}, {"not_scored": reasons[it["id"]]})
    return {"items": len(items), "ideas": ideas, "not_scored": sorted({t for r in reasons.values() for t in r})}


# ---------------------------------------------------------------- report, once approved

REPORT_VERSION = "watt-report-v1"
REPORT_MODEL = "claude-sonnet-5-5"
SECTIONS = ["catalyst", "valuation", "financial_quality", "risk", "bottom_line"]
REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["claims"],
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["section", "text", "refs"],
                "properties": {
                    "section": {"type": "string", "enum": SECTIONS},
                    "text": {"type": "string"},
                    "refs": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}


def report_facts(db: Db, thesis: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Everything the report may cite, plus the size as numbers."""
    ticker, cik = thesis["ticker"], thesis["cik"]
    word = {"long": "long (it looks cheap)", "short": "short (it looks expensive)"}[thesis["direction"]]
    facts: dict[str, dict[str, Any]] = {
        "T1": {"type": "idea", "text": f"Direction of the idea: {word}. Strength {float(thesis['score']):.2f} of 1."},
        "V1": {"type": "valuation", "text": thesis["rationale"]},
    }
    ids = ",".join(str(int(i)) for i in thesis["watt_item_ids"])
    items = db.select("watt_items", {"id": f"in.({ids})", "select": "*", "order": "id"}) if ids else []
    for n, it in enumerate(items, 1):
        text = f"[{it['theme']}] {it['summary']}"
        if it.get("deadline_note"):
            text += f" Deadline: {it['deadline_note']}."
        facts[f"W{n}"] = {"type": "news", "text": text, "url": it.get("source_url")}

    flags = db.select("quality_flags", {"cik": f"eq.{cik}", "select": "check,severity,message"})
    for n, fl in enumerate(flags, 1):
        facts[f"Q{n}"] = {"type": "quality", "text": f"Data-quality note: {fl['message']}"}

    dcf = db.select("dcf_models", {"cik": f"eq.{cik}", "select": "status,result"})
    res = (dcf[0]["result"] or {}) if dcf and dcf[0]["status"] == "ok" else {}
    hidden = any(fl["check"] == "dcf" and fl["severity"] == "hide" for fl in flags)
    if res.get("per_share") is not None and res.get("upside") is not None and not hidden:
        way = "above" if res["upside"] >= 0 else "below"
        facts["D1"] = {
            "type": "dcf",
            "text": f"DCF value: ${res['per_share']:,.2f} a share, {abs(res['upside']) * 100:.0f}% {way} the share price.",
        }
    debt = db.select("debt_profile", {"cik": f"eq.{cik}", "select": "result"})
    rate = (debt[0]["result"] or {}).get("avg_rate") if debt else None
    if rate is not None:
        facts["B1"] = {"type": "debt", "text": f"Average interest rate on its debt: {rate * 100:.1f}%."}
    risk = db.select("risk_stats", {"cik": f"eq.{cik}", "select": "result"})
    stats = (risk[0]["result"] or {}) if risk else {}
    beta, vol = (stats.get("beta") or {}).get("y1"), (stats.get("volatility") or {}).get("y1")
    if beta is not None:
        facts["R1"] = {"type": "risk", "text": f"1-year beta against the S&P 500: {beta:.2f}."}
    if vol is not None:
        facts["R2"] = {"type": "risk", "text": f"1-year volatility: {vol * 100:.0f}%."}
    price, _ = latest_price(db, ticker)
    size = size_idea(float(thesis["score"]), price or 0.0, vol)
    if size.shares:
        facts["S1"] = as_fact(size, ticker)
    return facts, asdict(size)


def run_report(settings: Any, thesis_id: int) -> dict[str, Any]:
    """Write the report for an approved idea. A second request for the same one costs nothing."""
    db = Db(settings.supabase_url, settings.supabase_secret_key)
    rows = db.select("theses", {"id": f"eq.{thesis_id}", "select": "*"})
    if not rows or rows[0]["status"] != "approved":
        return {"ok": False, "reason": "not an approved idea"}
    if db.select("watt_reports", {"thesis_id": f"eq.{thesis_id}", "select": "thesis_id"}):
        return {"ok": True, "reason": "already written"}
    thesis = rows[0]
    facts, size = report_facts(db, thesis)
    body = "\n".join(f"[{k}] {v['text']}" for k, v in facts.items())
    res = AiClient(settings.anthropic_api_key, db).json_call(
        model=REPORT_MODEL,
        purpose="watt-report",
        system=load_prompt("watt_report.v1.md"),
        user=f"Company: {thesis['ticker']}\n\nFACTS\n{body}",
        schema=REPORT_SCHEMA,
        max_tokens=2000,
        cik=thesis["cik"],
        effort="medium",
    )
    kept, dropped = verify_claims(res.data, facts)
    report = {
        "thesis_id": thesis_id,
        "version": REPORT_VERSION,
        "facts": facts,
        "sizing": size,
        "claims": kept,
        "dropped": dropped,
        "cost_usd": float(res.cost),
    }
    db.upsert("watt_reports", [report], on_conflict="thesis_id")
    return {"ok": True, "claims": len(kept), "dropped": len(dropped), "cost_usd": float(res.cost)}

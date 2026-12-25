"""Buy plans: the nightly check behind "remind me to buy this when it cools off".

Each plan is a stock the owner wants to buy after a news jump, with a buy zone (a % under the price
when the plan was made) and a deadline to decide even if the price never comes back down. In a test
of 812 news jumps (2015-2025), a 10% pullback came within six weeks only about a quarter of the time,
and the stocks that never dipped did better than the ones that did, so the deadline is as important
as the zone.

Every night, after prices update:
  - a plan whose price reaches its zone gets one "buy zone" alert;
  - a plan that reaches its deadline without being bought or dropped gets one "decision day" alert.
Alerts are stored (the site shows them as a banner) and sent as a phone push through ntfy, to the
private topic kept in plan_settings. Code only, no AI.
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, date, datetime
from typing import Any

import httpx

from ei.db import Db
from ei.jobs import _today_et

log = logging.getLogger(__name__)

SITE = "https://earnings-intel-eight.vercel.app"
NTFY = "https://ntfy.sh"
OPEN = ("watching", "in_zone", "deadline")


def money(x: float) -> str:
    return f"${x:,.0f}" if x >= 100 else f"${x:,.2f}"


def day(d: date | str) -> str:
    d = date.fromisoformat(str(d)[:10])
    return f"{d:%b} {d.day}"


def zone_price(plan: dict[str, Any]) -> float:
    return float(plan["hype_price"]) * (1 - float(plan["dip_pct"]) / 100)


def tranche(plan: dict[str, Any], second: bool) -> float | None:
    """Dollars for this buy: the second half of a half-and-half plan, or the whole amount."""
    amt = plan.get("amount_usd")
    if amt in (None, ""):
        return None
    amt = float(amt)
    return amt / 2 if plan.get("split") == "half" and second else amt


def size_line(plan: dict[str, Any], price: float, second: bool = True) -> str:
    dollars = tranche(plan, second)
    if not dollars:
        return "Your plan: buy now."
    shares = math.floor(dollars / price) if price > 0 else 0
    what = "the second half, " if plan.get("split") == "half" and second else ""
    about = (
        f" (about {shares} share{'s' if shares != 1 else ''})"
        if shares >= 1
        else " (less than one share; a fractional share would cover it)"
    )
    return f"Your plan: buy {what}{money(dollars)}{about}."


def zone_message(plan: dict[str, Any], price: float) -> tuple[str, str]:
    t = plan["ticker"]
    title = f"{t} hit your buy zone"
    body = (
        f"{t} is at ${price:,.2f}, {float(plan['dip_pct']):g}% or more under the ${float(plan['hype_price']):,.2f} "
        f"when you planned it on {day(plan['created_at'])}. {size_line(plan, price)} Decide by {day(plan['deadline'])}."
    )
    return title, body


def deadline_message(plan: dict[str, Any], price: float) -> tuple[str, str]:
    t = plan["ticker"]
    hype = float(plan["hype_price"])
    move = (price / hype - 1) * 100
    title = f"Decision day for {t}"
    if plan.get("zone_hit_on"):
        body = (
            f"{t} reached your buy zone on {day(plan['zone_hit_on'])} at ${float(plan['zone_hit_price']):,.2f} and is now "
            f"${price:,.2f}. If you bought, mark it bought. Otherwise decide today: {size_line(plan, price)[len('Your plan: ') :]} Or drop it."
        )
    else:
        body = (
            f"{t} never dipped {float(plan['dip_pct']):g}%. It's ${price:,.2f}, {'up' if move >= 0 else 'down'} {abs(move):.1f}% "
            f"since you planned it at ${hype:,.2f}. {size_line(plan, price)} Or drop it. Waiting longer for a dip has usually cost more than it saved."
        )
    return title, body


def latest_price(db: Db, ticker: str) -> tuple[float, str] | None:
    """Last close from the price history, or the delayed quote kept for the 500 largest companies."""
    rows = db.select("prices", {"ticker": f"eq.{ticker}", "select": "date,close", "order": "date.desc", "limit": "1"})
    if rows and rows[0].get("close"):
        return float(rows[0]["close"]), str(rows[0]["date"])
    t = db.select("tickers", {"ticker": f"eq.{ticker}", "select": "cik", "limit": "1"})
    if not t:
        return None
    lite = db.select("lite_companies", {"cik": f"eq.{t[0]['cik']}", "select": "snapshot", "limit": "1"})
    snap = (lite[0].get("snapshot") or {}) if lite else {}
    if isinstance(snap.get("price"), (int, float)) and snap["price"] > 0:
        return float(snap["price"]), str(snap.get("price_date") or "")[:10]
    return None


def push(
    topic: str | None, title: str, body: str, ticker: str | None = None, client: httpx.Client | None = None
) -> bool:
    """Phone notification through ntfy. Returns False (and the alert stays on the site) if it can't send."""
    if not topic:
        return False
    headers = {"Title": title.encode("ascii", "ignore").decode(), "Tags": "chart_with_upwards_trend"}
    if ticker:
        headers["Click"] = f"{SITE}/c/{ticker}"
    try:
        c = client or httpx.Client(timeout=20)
        r = c.post(f"{NTFY}/{topic}", content=body.encode(), headers=headers)
        return r.status_code < 300
    except httpx.HTTPError as e:
        log.warning("push failed: %s", e)
        return False


def check(db: Db, today: date | None = None, client: httpx.Client | None = None) -> dict[str, Any]:
    today = today or _today_et()
    settings = (db.select("plan_settings", {"id": "eq.1", "select": "ntfy_topic"}) or [{}])[0]
    topic = settings.get("ntfy_topic")
    plans = db.select("buy_plans", {"status": f"in.({','.join(OPEN)})", "select": "*", "order": "id"})
    out: dict[str, Any] = {"checked": len(plans), "zone": [], "deadline": [], "no_price": []}
    for p in plans:
        px = latest_price(db, p["ticker"])
        if not px:
            out["no_price"].append(p["ticker"])
            continue
        price, pdate = px
        upd: dict[str, Any] = {
            "last_price": price,
            "last_price_date": pdate or None,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        high = max(float(p.get("high_price") or p["hype_price"]), price)
        upd["high_price"] = high
        alerts: list[tuple[str, str, str]] = []
        if not p.get("zone_hit_on") and price <= zone_price(p):
            upd |= {"zone_hit_on": pdate or today.isoformat(), "zone_hit_price": price, "status": "in_zone"}
            alerts.append(("zone", *zone_message(p, price)))
            out["zone"].append(p["ticker"])
        if not p.get("deadline_alerted_on") and today >= date.fromisoformat(str(p["deadline"])):
            merged = {**p, **upd}
            upd |= {"deadline_alerted_on": today.isoformat(), "status": "deadline"}
            alerts.append(("deadline", *deadline_message(merged, price)))
            out["deadline"].append(p["ticker"])
        db.update("buy_plans", {"id": p["id"]}, upd)
        for kind, title, body in alerts:
            sent = push(topic, title, body, p["ticker"], client)
            db.insert(
                "plan_alerts",
                {"plan_id": p["id"], "kind": kind, "price": price, "message": f"{title}. {body}", "pushed": sent},
                returning=False,
            )
    # closed plans keep their price current for a year, so the results log can compare "now vs planned"
    since = date.fromordinal(today.toordinal() - 365).isoformat()
    for p in db.select(
        "buy_plans", {"status": "in.(bought,dropped)", "closed_on": f"gte.{since}", "select": "id,ticker"}
    ):
        px = latest_price(db, p["ticker"])
        if px:
            db.update("buy_plans", {"id": p["id"]}, {"last_price": px[0], "last_price_date": px[1] or None})
    return out


def test_push(db: Db, client: httpx.Client | None = None) -> bool:
    settings = (db.select("plan_settings", {"id": "eq.1", "select": "ntfy_topic"}) or [{}])[0]
    return push(
        settings.get("ntfy_topic"),
        "Earnings Intel reminders are on",
        "You'll get a note here when a stock hits your buy zone, and on its decision day if it never does.",
        client=client,
    )

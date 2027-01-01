"""Command line entry point used by GitHub Actions.

python -m ei.cli tickers
python -m ei.cli analyze AAPL [--job-id 12]
python -m ei.cli refresh
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Any

from ei.config import Settings
from ei.jobs import analyze, refresh_all, refresh_tickers, retry_deferred

CBOE_REFUSED = (
    "::warning::Cboe is refusing our requests, so {what} were not updated. "
    "Ask Cboe for approval, or set CBOE_DATA=off to stop asking."
)


def _all_failed(res: dict[str, Any]) -> bool:
    """Every company errored, and there were several: the step is broken, not one company's odd data."""
    bad = [str(v).startswith("error") or (isinstance(v, dict) and v.get("status") == "error") for v in res.values()]
    return len(bad) >= 5 and all(bad)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="ei")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tickers")
    a = sub.add_parser("analyze")
    a.add_argument("ticker")
    a.add_argument("--job-id", type=int, default=None)
    a.add_argument(
        "--background",
        action="store_true",
        help="re-read without marking it as a user's company or calling Alpha Vantage",
    )
    sub.add_parser("refresh")
    sub.add_parser("retry-deferred")
    sub.add_parser("backfill-calls")
    rv = sub.add_parser("reverify")
    rv.add_argument("ticker")
    c = sub.add_parser("calls")
    c.add_argument("ticker")
    c.add_argument("period_a")
    c.add_argument("period_b")
    c.add_argument("--job-id", type=int, default=None)
    ins = sub.add_parser("insiders")
    ins.add_argument("ticker", nargs="?", default=None)
    sub.add_parser("quality")
    sub.add_parser("macro")
    sub.add_parser("short-interest")
    px = sub.add_parser("proxy")
    px.add_argument("ticker", nargs="?", default=None)
    sc = sub.add_parser("supply")
    sc.add_argument("ticker", nargs="?", default=None)
    dbt = sub.add_parser("debt")
    dbt.add_argument("ticker", nargs="?", default=None)
    ev = sub.add_parser("events")
    ev.add_argument("--days", type=int, default=3)
    sub.add_parser("recap")
    pl = sub.add_parser("plans", help="nightly buy-plan check: buy zones and decision days, phone push")
    pl.add_argument("--test", action="store_true", help="send a test push instead of checking plans")
    lt = sub.add_parser("lite")
    lt.add_argument("ticker", nargs="?", default=None)
    lt.add_argument("--full", action="store_true")
    sg = sub.add_parser("segments")
    sg.add_argument("ticker", nargs="?", default=None)
    hd = sub.add_parser("holders")
    hd.add_argument("--force", action="store_true")
    sub.add_parser("earnings-calendar")
    sub.add_parser("universe")
    lp = sub.add_parser("load-prices", help="price history for tickers (default: the chart-comparison ETFs)")
    lp.add_argument("tickers", nargs="*")
    lp.add_argument("--recheck", action="store_true", help="re-adjust for dividends and splits even if up to date")
    dm = sub.add_parser("daily-mark")
    dm.add_argument("status", choices=["running", "done", "failed"])
    dm.add_argument("job_id", nargs="?", default=None)
    dm.add_argument("--note", default=None, help="which steps failed")
    al = sub.add_parser("autoload")
    al.add_argument("--n", type=int, default=10)
    sub.add_parser("coverage")
    rk = sub.add_parser("risk")
    rk.add_argument("ticker", nargs="?", default=None)
    rk.add_argument("--missing", action="store_true", help="only companies with no risk stats yet")
    rk.add_argument("--stale", action="store_true", help="missing, or older than the latest price day")
    sub.add_parser("fix-sectors")
    au = sub.add_parser("auto-research")
    au.add_argument("--max", type=int, default=15)
    au.add_argument("--no-batch", action="store_true", help="normal API calls, one company at a time")
    au.add_argument("--workers", type=int, default=6)
    sub.add_parser("batch-check", help="one tiny Haiku call through the Batches API (about $0.0001)")
    op = sub.add_parser("options")
    op.add_argument("ticker", nargs="?", default=None)
    op.add_argument("--stale", action="store_true", help="skip stocks already read since the latest trading day")
    hdd = sub.add_parser("holders-debug")
    hdd.add_argument("ticker")
    sg = sub.add_parser("sector-growth")
    sg.add_argument("--force", action="store_true")
    dc = sub.add_parser("dcf")
    dc.add_argument("ticker", nargs="?", default=None)
    dc.add_argument("--stale", action="store_true", help="only companies whose price changed since their DCF")
    cs = sub.add_parser("cases")
    cs.add_argument("ticker")
    btc = sub.add_parser("backtest-collect")
    btc.add_argument("--max-annual", type=int, default=40)
    sub.add_parser("backtest-run")
    sub.add_parser("watt-score", help="score the past week of Watt Street items (free, no AI)")
    sub.add_parser("watt-track", help="how following the Watt Street news would have done (free, no AI)")
    wr = sub.add_parser("watt-report", help="write the report for an approved Watt Street idea (AI, 2-4 cents)")
    wr.add_argument("thesis_id", type=int)
    pr = sub.add_parser("peers")
    pr.add_argument("ticker")
    pr.add_argument("--job-id", type=int, default=None)
    pr.add_argument("--set", default=None, help="comma-separated peer tickers (edited list)")
    pr.add_argument("--n", type=int, default=None, help="re-pick automatically with this many peers")
    bc = sub.add_parser(
        "brief-cases-check", help="one combined brief+cases call on a company's latest facts; saves nothing"
    )
    bc.add_argument("ticker")
    br = sub.add_parser("brief")
    br.add_argument("ticker")
    br.add_argument("period_a")
    br.add_argument("period_b")
    br.add_argument("--job-id", type=int, default=None)
    args = p.parse_args(argv)
    # Cboe delayed quotes need Cboe's approval for public use; CBOE_DATA=off stops fetching them
    if os.environ.get("CBOE_DATA") == "off" and args.cmd in ("options", "lite"):
        print(json.dumps({"skipped": "CBOE_DATA=off"}))
        return 0

    settings = Settings.from_env()
    if args.cmd == "tickers":
        print(json.dumps({"tickers": refresh_tickers(settings)}))
    elif args.cmd == "analyze":
        print(json.dumps(analyze(settings, args.ticker, job_id=args.job_id, primary=not args.background)))
    elif args.cmd == "refresh":
        res = refresh_all(settings)
        print(json.dumps(res))
        # let later workflow steps skip work when the market had no new trading day
        gh_out = os.environ.get("GITHUB_OUTPUT")
        if gh_out:
            with open(gh_out, "a") as fh:
                fh.write(f"new_trading_day={'true' if res['new_trading_day'] else 'false'}\n")
    elif args.cmd == "calls":
        from ei.calls.run import compare_calls

        print(json.dumps(compare_calls(settings, args.ticker, args.period_a, args.period_b, job_id=args.job_id)))
    elif args.cmd == "sector-growth":
        from ei.sector_growth import refresh

        print(json.dumps(refresh(settings, only_stale=not args.force)))
    elif args.cmd == "insiders":
        from ei.insiders import run_all as run_insiders

        print(json.dumps(run_insiders(settings, [args.ticker.upper()] if args.ticker else None), default=str))
    elif args.cmd == "plans":
        from ei.db import Db
        from ei.plans import check as check_plans
        from ei.plans import test_push

        db = Db(settings.supabase_url, settings.supabase_secret_key)
        print(json.dumps({"test_push_sent": test_push(db)} if args.test else check_plans(db), default=str))
    elif args.cmd == "lite":
        from ei.lite import run as run_lite

        tks = [t.upper() for t in args.ticker.split(",")] if args.ticker else None
        lite = run_lite(settings, full=True if args.full else None, tickers=tks)
        print(json.dumps(lite, default=str))
        if lite["cboe_refused"]:
            print(CBOE_REFUSED.format(what="prices for the 500 largest companies"))
    elif args.cmd == "recap":
        from ei.db import Db
        from ei.recap import run as run_recap

        print(json.dumps(run_recap(Db(settings.supabase_url, settings.supabase_secret_key)), default=str))
    elif args.cmd == "events":
        from ei.db import Db
        from ei.events import run as run_events
        from ei.sec import SecClient

        sec_c = SecClient(settings.sec_user_agent)
        try:
            print(
                json.dumps(run_events(Db(settings.supabase_url, settings.supabase_secret_key), sec_c, days=args.days))
            )
        finally:
            sec_c.close()
    elif args.cmd == "debt":
        from ei.db import Db
        from ei.debt import run as run_debt
        from ei.sec import SecClient

        sec_d = SecClient(settings.sec_user_agent)
        try:
            tks = [t.upper() for t in args.ticker.split(",")] if args.ticker else None
            print(json.dumps(run_debt(Db(settings.supabase_url, settings.supabase_secret_key), sec_d, tks)))
        finally:
            sec_d.close()
    elif args.cmd == "supply":
        from ei.supply import run as run_supply

        tks = [t.upper() for t in args.ticker.split(",")] if args.ticker else None
        print(json.dumps(run_supply(settings, tks)))
    elif args.cmd == "proxy":
        from ei.proxy import run as run_proxy

        tks = [t.upper() for t in args.ticker.split(",")] if args.ticker else None
        print(json.dumps(run_proxy(settings, tks)))
    elif args.cmd == "short-interest":
        from ei.db import Db
        from ei.short_interest import run as run_short

        print(json.dumps(run_short(Db(settings.supabase_url, settings.supabase_secret_key))))
    elif args.cmd == "macro":
        from ei.db import Db
        from ei.macro import run as run_macro

        print(json.dumps(run_macro(Db(settings.supabase_url, settings.supabase_secret_key))))
    elif args.cmd == "quality":
        from ei.db import Db
        from ei.quality import run as run_quality

        print(json.dumps(run_quality(Db(settings.supabase_url, settings.supabase_secret_key)), default=str))
    elif args.cmd == "segments":
        from ei.segments import run_all as run_segments

        print(json.dumps(run_segments(settings, [args.ticker.upper()] if args.ticker else None), default=str))
    elif args.cmd == "holders":
        from ei.holders import refresh as refresh_holders

        print(json.dumps(refresh_holders(settings, force=args.force), default=str))
    elif args.cmd == "holders-debug":
        from ei.holders_debug import debug

        print(json.dumps(debug(settings, args.ticker.upper()), default=str))
    elif args.cmd == "daily-mark":
        from ei.jobs import mark_daily

        print(json.dumps(mark_daily(settings, args.status, int(args.job_id) if args.job_id else None, args.note)))
    elif args.cmd == "load-prices":
        from ei.db import Db
        from ei.jobs import COMPARE_ETFS, load_prices
        from ei.prices import TiingoProvider

        db = Db(settings.supabase_url, settings.supabase_secret_key)
        tp = TiingoProvider(settings.tiingo_api_key)
        try:
            print(json.dumps({t: load_prices(db, tp, t, args.recheck) for t in (args.tickers or COMPARE_ETFS)}))
        finally:
            tp.close()
    elif args.cmd == "universe":
        from ei.universe import refresh_universe

        print(json.dumps(refresh_universe(settings)))
    elif args.cmd == "autoload":
        from ei.universe import autoload

        print(json.dumps(autoload(settings, args.n)))
    elif args.cmd == "coverage":
        from ei.coverage import run as run_coverage

        print(json.dumps(run_coverage(settings)))
    elif args.cmd == "risk":
        from ei.risk import run_all as run_risk

        print(
            json.dumps(
                run_risk(
                    settings,
                    [args.ticker.upper()] if args.ticker else None,
                    missing_only=args.missing,
                    stale_only=args.stale,
                ),
                default=str,
            )
        )
    elif args.cmd == "fix-sectors":
        from ei.sectors import fix_all

        print(json.dumps(fix_all(settings)))
    elif args.cmd == "auto-research":
        from ei.auto import run as run_auto

        print(
            json.dumps(
                run_auto(settings, max_companies=args.max, batch=not args.no_batch, workers=args.workers),
                default=str,
            )
        )
    elif args.cmd == "batch-check":
        import time

        from ei.ai import HAIKU, AiClient
        from ei.db import Db

        db = Db(settings.supabase_url, settings.supabase_secret_key)
        t = time.monotonic()
        check = AiClient(settings.anthropic_api_key, db, batch=True).json_call(
            model=HAIKU,
            purpose="batch-check",
            system="Answer with the JSON asked for.",
            user='Return {"ok": true}.',
            schema={
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
            max_tokens=50,
        )
        last = db.select("ai_spend", {"purpose": "eq.batch-check", "order": "created_at.desc", "limit": "1"})
        print(
            json.dumps(
                {
                    "result": check.data,
                    "seconds": round(time.monotonic() - t),
                    "batched": bool(last and last[0].get("batch")),
                    "cost_usd": str(check.cost),
                }
            )
        )
    elif args.cmd == "options":
        from ei.options import REFUSED
        from ei.options import run_all as run_options

        opts = run_options(settings, [args.ticker.upper()] if args.ticker else None, stale_only=args.stale)
        print(json.dumps(opts, default=str))
        if opts and all(v == REFUSED for v in opts.values()):
            print(CBOE_REFUSED.format(what="options"))
        return int(_all_failed(opts))
    elif args.cmd == "earnings-calendar":
        from ei.earnings_calendar import refresh as refresh_calendar

        print(json.dumps(refresh_calendar(settings)))
    elif args.cmd == "dcf":
        from ei.dcf import run_all

        dcfs = run_all(settings, [args.ticker.upper()] if args.ticker else None, stale_only=args.stale)
        print(json.dumps(dcfs, default=str))
        return int(_all_failed(dcfs))
    elif args.cmd == "cases":
        from ei.filings.cases import run_cases

        print(json.dumps(run_cases(settings, args.ticker)))
    elif args.cmd == "backtest-collect":
        from ei.backtest import collect

        print(json.dumps(collect(settings, max_annual=args.max_annual)))
    elif args.cmd == "backtest-run":
        from ei.backtest import run as run_backtest

        print(json.dumps(run_backtest(settings)))
    elif args.cmd == "peers":
        from ei.peers import run_peers

        override = [t for t in args.set.split(",") if t.strip()] if args.set else None
        print(json.dumps(run_peers(settings, args.ticker, job_id=args.job_id, override=override, n=args.n)))
    elif args.cmd == "watt-score":
        from ei.db import Db
        from ei.jobs import _today_et
        from ei.watt import score

        print(json.dumps(score(Db(settings.supabase_url, settings.supabase_secret_key), _today_et())))
    elif args.cmd == "watt-track":
        from ei.db import Db
        from ei.jobs import _today_et
        from ei.prices import TiingoProvider
        from ei.watt_track import track

        tiingo = TiingoProvider(settings.tiingo_api_key)
        print(json.dumps(track(Db(settings.supabase_url, settings.supabase_secret_key), tiingo, _today_et())))
        tiingo.close()
    elif args.cmd == "watt-report":
        from ei.watt import run_report

        report = run_report(settings, args.thesis_id)
        print(json.dumps(report))
        return int(not report["ok"])
    elif args.cmd == "brief-cases-check":
        from datetime import date as _date

        from ei.ai import AiClient
        from ei.db import Db
        from ei.filings import brief as brief_mod
        from ei.filings.cases import case_facts, scenario_numbers

        db = Db(settings.supabase_url, settings.supabase_secret_key)
        company = db.select("companies", {"ticker": f"eq.{args.ticker.upper()}", "select": "*"})[0]
        latest = db.select(
            "briefs",
            {
                "cik": f"eq.{company['cik']}",
                "select": "period_a,period_b,inputs,claims",
                "order": "period_b.desc,created_at.desc",
                "limit": "1",
            },
        )[0]
        old_cases = db.select("stock_cases", {"cik": f"eq.{company['cik']}", "select": "claims,cost_usd"})
        bfacts = latest["inputs"]["facts"]
        numbers = scenario_numbers(db, company, _date.today())
        cfacts = case_facts(db, company, numbers, bfacts) if numbers else bfacts
        out = brief_mod.write_brief_and_cases(
            AiClient(settings.anthropic_api_key, db, batch=False),
            bfacts,
            cfacts,
            company["name"],
            latest["period_a"],
            latest["period_b"],
            company["cik"],
        )
        print(
            json.dumps(
                {
                    "ticker": company["ticker"],
                    "cost_usd": out["brief"]["cost_usd"],
                    "brief": {
                        "kept": len(out["brief"]["claims"]),
                        "dropped": len(out["brief"]["dropped"]),
                        "before": len(latest["claims"]),
                    },
                    "cases": {
                        "kept": len(out["cases"]["claims"]),
                        "dropped": len(out["cases"]["dropped"]),
                        "before": len(old_cases[0]["claims"]) if old_cases else None,
                    },
                    "brief_claims": [f"{c['section']}: {c['text']}" for c in out["brief"]["claims"]],
                    "case_claims": [f"{c['section']}: {c['text']}" for c in out["cases"]["claims"]],
                    "dropped": [
                        f"{d['section']}: {d['reason']}" for d in out["brief"]["dropped"] + out["cases"]["dropped"]
                    ],
                },
                indent=1,
            )
        )
    elif args.cmd == "brief":
        from ei.filings.run import run_brief

        print(json.dumps(run_brief(settings, args.ticker, args.period_a, args.period_b, job_id=args.job_id)))
    elif args.cmd == "reverify":
        from ei.calls.run import reverify

        print(json.dumps(reverify(settings, args.ticker)))
    elif args.cmd == "backfill-calls":
        from ei.calls.run import backfill_all

        print(json.dumps(backfill_all(settings)))
    elif args.cmd == "retry-deferred":
        print(json.dumps({"retried": retry_deferred(settings)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

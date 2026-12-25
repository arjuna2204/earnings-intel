import type { NextRequest } from "next/server";
import { insert, select, update } from "@/lib/db";
import { isOwner } from "@/lib/owner";
import { addDays, defaults, latestPrice, toPlan, todayEt, type PlanAlert } from "@/lib/plans";

const T = /^[A-Z][A-Z0-9.\-]{0,9}$/;
const NO_STORE = { "Cache-Control": "private, no-store" };
const denied = () => Response.json({ error: "Owner only" }, { status: 401, headers: NO_STORE });

function num(v: unknown, min: number, max: number): number | null {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN;
  return Number.isFinite(n) && n >= min && n <= max ? n : null;
}

/** The owner's plans (open and closed), unseen alerts and plan defaults. */
export async function GET(req: NextRequest) {
  if (!(await isOwner(req))) return denied();
  const [rows, alerts, d] = await Promise.all([
    select<Record<string, unknown>>("buy_plans", { select: "*", order: "created_at.desc", limit: "200" }),
    select<PlanAlert & { price: unknown }>("plan_alerts", { seen: "eq.false", select: "id,plan_id,kind,price,message,created_at", order: "created_at.desc", limit: "20" }),
    defaults(),
  ]);
  return Response.json({ plans: rows.map(toPlan), alerts: alerts.map((a) => ({ ...a, price: a.price == null ? null : Number(a.price) })), defaults: d }, { headers: NO_STORE });
}

/** Make a plan. The planned ("hype") price is the latest price the site has for the stock. */
export async function POST(req: NextRequest) {
  if (!(await isOwner(req))) return denied();
  const b = (await req.json().catch(() => ({}))) as Record<string, unknown>;
  const ticker = String(b.ticker ?? "").toUpperCase();
  if (!T.test(ticker)) return Response.json({ error: "Unknown ticker" }, { status: 400 });
  const open = await select<{ id: number }>("buy_plans", { ticker: `eq.${ticker}`, status: "in.(watching,in_zone,deadline)", select: "id", limit: "1" });
  if (open.length) return Response.json({ error: `You already have an open plan for ${ticker}.` }, { status: 409 });
  const px = await latestPrice(ticker);
  if (!px) return Response.json({ error: `No price for ${ticker} yet.` }, { status: 400 });
  const d = await defaults();
  const dip = num(b.dip_pct, 0.5, 50) ?? d.default_dip;
  const days = num(b.days, 1, 365) ?? d.default_days;
  const amount = b.amount_usd === null || b.amount_usd === "" ? null : (num(b.amount_usd, 1, 10_000_000) ?? d.default_amount);
  const split = b.split === "all" || b.split === "half" ? b.split : d.default_split;
  const reason = typeof b.reason === "string" ? b.reason.trim().slice(0, 280) || null : null;
  const plan = await insert<Record<string, unknown>>("buy_plans", {
    ticker,
    name: px.name,
    hype_price: px.price,
    last_price: px.price,
    last_price_date: px.date || null,
    high_price: px.price,
    dip_pct: dip,
    deadline: addDays(todayEt(), Math.round(days)),
    amount_usd: amount,
    split,
    reason,
  });
  return Response.json({ plan: toPlan(plan) }, { headers: NO_STORE });
}

/**
 * Change a plan or settings:
 *   { id, action: "bought", price? } · { id, action: "drop" } · { id, action: "reopen" }
 *   { id, action: "edit", dip_pct?, deadline?, amount_usd?, split?, reason? }
 *   { seen: [alertIds] } · { defaults: { default_amount?, default_dip?, default_days?, default_split? } }
 */
export async function PATCH(req: NextRequest) {
  if (!(await isOwner(req))) return denied();
  const b = (await req.json().catch(() => ({}))) as Record<string, unknown>;
  const now = new Date().toISOString();
  if (Array.isArray(b.seen)) {
    const ids = b.seen.map(Number).filter((n) => Number.isInteger(n) && n > 0).slice(0, 50);
    for (const id of ids) await update("plan_alerts", { id }, { seen: true });
    return Response.json({ ok: true }, { headers: NO_STORE });
  }
  if (b.defaults && typeof b.defaults === "object") {
    const x = b.defaults as Record<string, unknown>;
    const v: Record<string, unknown> = { updated_at: now };
    const amt = num(x.default_amount, 1, 10_000_000);
    const dip = num(x.default_dip, 0.5, 50);
    const days = num(x.default_days, 1, 365);
    if (amt != null) v.default_amount = amt;
    if (dip != null) v.default_dip = dip;
    if (days != null) v.default_days = Math.round(days);
    if (x.default_split === "half" || x.default_split === "all") v.default_split = x.default_split;
    await update("plan_settings", { id: 1 }, v);
    return Response.json({ defaults: await defaults() }, { headers: NO_STORE });
  }
  const id = num(b.id, 1, Number.MAX_SAFE_INTEGER);
  if (id == null) return Response.json({ error: "Missing plan" }, { status: 400 });
  const [row] = await select<Record<string, unknown>>("buy_plans", { id: `eq.${id}`, select: "*" });
  if (!row) return Response.json({ error: "No such plan" }, { status: 404 });
  const plan = toPlan(row);
  const v: Record<string, unknown> = { updated_at: now };
  if (b.action === "bought") {
    v.status = "bought";
    v.bought_on = todayEt();
    v.bought_price = num(b.price, 0.0001, 10_000_000) ?? plan.last_price ?? plan.hype_price;
    v.closed_on = todayEt();
  } else if (b.action === "drop") {
    v.status = "dropped";
    v.closed_on = todayEt();
  } else if (b.action === "reopen") {
    v.status = plan.zone_hit_on ? "in_zone" : "watching";
    v.closed_on = null;
    v.bought_on = null;
    v.bought_price = null;
    if (plan.deadline < todayEt()) {
      v.deadline = addDays(todayEt(), 14);
      v.deadline_alerted_on = null;
    }
  } else if (b.action === "edit") {
    const dip = num(b.dip_pct, 0.5, 50);
    if (dip != null && dip !== plan.dip_pct) {
      v.dip_pct = dip;
      v.zone_hit_on = null; // a new zone gets its own alert
      v.zone_hit_price = null;
      if (plan.status === "in_zone") v.status = "watching";
    }
    if (typeof b.deadline === "string" && /^\d{4}-\d{2}-\d{2}$/.test(b.deadline) && b.deadline !== plan.deadline) {
      v.deadline = b.deadline;
      v.deadline_alerted_on = null;
      if (plan.status === "deadline") v.status = plan.zone_hit_on ? "in_zone" : "watching";
    }
    if (b.amount_usd === null || b.amount_usd === "") v.amount_usd = null;
    else if (num(b.amount_usd, 1, 10_000_000) != null) v.amount_usd = num(b.amount_usd, 1, 10_000_000);
    if (b.split === "half" || b.split === "all") v.split = b.split;
    if (typeof b.reason === "string") v.reason = b.reason.trim().slice(0, 280) || null;
  } else {
    return Response.json({ error: "Unknown action" }, { status: 400 });
  }
  await update("buy_plans", { id }, v);
  const [fresh] = await select<Record<string, unknown>>("buy_plans", { id: `eq.${id}`, select: "*" });
  return Response.json({ plan: toPlan(fresh) }, { headers: NO_STORE });
}

import "server-only";
import { select } from "@/lib/db";

export type PlanStatus = "watching" | "in_zone" | "deadline" | "bought" | "dropped";

export type BuyPlan = {
  id: number;
  ticker: string;
  name: string | null;
  created_at: string;
  hype_price: number;
  reason: string | null;
  dip_pct: number;
  deadline: string;
  amount_usd: number | null;
  split: "half" | "all";
  status: PlanStatus;
  last_price: number | null;
  last_price_date: string | null;
  high_price: number | null;
  zone_hit_on: string | null;
  zone_hit_price: number | null;
  deadline_alerted_on: string | null;
  bought_on: string | null;
  bought_price: number | null;
  closed_on: string | null;
};

export type PlanAlert = { id: number; plan_id: number; kind: "zone" | "deadline"; price: number | null; message: string; created_at: string };

export type PlanDefaults = { default_amount: number; default_dip: number; default_days: number; default_split: "half" | "all" };

const NUM = ["hype_price", "dip_pct", "amount_usd", "last_price", "high_price", "zone_hit_price", "bought_price"] as const;

/** PostgREST returns numeric columns as strings. */
export function toPlan(r: Record<string, unknown>): BuyPlan {
  const p = { ...r } as Record<string, unknown>;
  for (const k of NUM) p[k] = p[k] == null || p[k] === "" ? null : Number(p[k]);
  return p as unknown as BuyPlan;
}

export async function defaults(): Promise<PlanDefaults> {
  const r = (await select<Record<string, unknown>>("plan_settings", { id: "eq.1", select: "default_amount,default_dip,default_days,default_split" }))[0] ?? {};
  return {
    default_amount: Number(r.default_amount ?? 1000),
    default_dip: Number(r.default_dip ?? 5),
    default_days: Number(r.default_days ?? 42),
    default_split: r.default_split === "all" ? "all" : "half",
  };
}

/** Latest close from the price history, else the delayed quote kept for the 500 largest companies. */
export async function latestPrice(ticker: string): Promise<{ price: number; date: string; name: string | null } | null> {
  const [rows, t] = await Promise.all([
    select<{ date: string; close: number }>("prices", { ticker: `eq.${ticker}`, select: "date,close", order: "date.desc", limit: "1" }),
    select<{ cik: number; name: string }>("tickers", { ticker: `eq.${ticker}`, select: "cik,name", limit: "1" }),
  ]);
  const name = t[0]?.name ?? null;
  if (rows[0]?.close) return { price: Number(rows[0].close), date: rows[0].date, name };
  if (!t[0]) return null;
  const lite = await select<{ snapshot: { price?: number; price_date?: string } | null }>("lite_companies", { cik: `eq.${t[0].cik}`, select: "snapshot", limit: "1" });
  const s = lite[0]?.snapshot;
  return s && typeof s.price === "number" && s.price > 0 ? { price: s.price, date: String(s.price_date ?? "").slice(0, 10), name } : null;
}

export function todayEt(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
}

export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

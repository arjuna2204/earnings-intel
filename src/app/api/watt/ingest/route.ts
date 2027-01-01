import type { NextRequest } from "next/server";
import { insertNew, select } from "@/lib/db";
import { same } from "@/lib/owner";

/**
 * Save-only door for the daily research scan: POST { items: [{ theme, summary, tickers, source_url,
 * time_sensitive?, deadline_note?, calls? }] } with "Authorization: Bearer <WATT_INGEST_SECRET>".
 * It can add news items dated today and nothing else: no reading, changing or deleting. The daily
 * limit keeps a leaked code from filling the database.
 */

const MAX_ITEMS = 10;
const MAX_PER_DAY = 30;
const MAX_BODY = 50_000;
const TICKER = /^[A-Z]{1,5}([.-][A-Z])?$/;

const reply = (body: Record<string, unknown>, status = 200) => Response.json(body, { status, headers: { "Cache-Control": "private, no-store" } });

/** { "CEG": "buy" }: good ("buy") or bad ("sell") news for a stock the item names. */
function calls(v: unknown, tickers: string[]): Record<string, string> {
  if (v == null) return {};
  if (typeof v !== "object" || Array.isArray(v)) throw new Bad('calls must look like {"CEG": "buy"}');
  return Object.fromEntries(
    Object.entries(v).map(([t, c]) => {
      const ticker = t.trim().toUpperCase();
      if (!tickers.includes(ticker)) throw new Bad("calls names a stock that isn't in tickers");
      if (c !== "buy" && c !== "sell") throw new Bad("each call must be buy or sell");
      return [ticker, c];
    }),
  );
}

class Bad extends Error {}

function text(v: unknown, name: string, max: number): string {
  const s = typeof v === "string" ? v.replace(/\s+/g, " ").trim() : "";
  if (!s) throw new Bad(`${name} is missing`);
  if (s.length > max) throw new Bad(`${name} is over ${max} characters`);
  return s;
}

function webLink(v: unknown): string {
  const s = text(v, "source_url", 500);
  if (!URL.canParse(s) || !/^https?:\/\//i.test(s)) throw new Bad("source_url is not a web address");
  return s;
}

function parse(raw: unknown, scan_date: string) {
  const x = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  if (!Array.isArray(x.tickers) || x.tickers.length > 10) throw new Bad("tickers must be a list of up to 10");
  const tickers = x.tickers.map((t) => String(t).trim().toUpperCase());
  const odd = tickers.find((t) => !TICKER.test(t));
  if (odd !== undefined) throw new Bad(`"${odd.slice(0, 20)}" is not a ticker`);
  const unique = [...new Set(tickers)];
  return {
    scan_date,
    theme: text(x.theme, "theme", 200),
    summary: text(x.summary, "summary", 1000),
    tickers: unique,
    calls: calls(x.calls, unique),
    source_url: webLink(x.source_url),
    time_sensitive: x.time_sensitive === true,
    deadline_note: x.deadline_note == null || x.deadline_note === "" ? null : text(x.deadline_note, "deadline_note", 300),
  };
}

export async function POST(req: NextRequest) {
  const secret = process.env.WATT_INGEST_SECRET ?? "";
  if (secret.length < 32) return reply({ error: "WATT_INGEST_SECRET isn't set up on the site (32+ characters)" }, 503);
  if (!same(req.headers.get("authorization") ?? "", `Bearer ${secret}`)) return reply({ error: "Wrong code" }, 401);

  const body = await req.text();
  if (body.length > MAX_BODY) return reply({ error: "Too much text" }, 413);
  let items: unknown;
  try {
    items = (JSON.parse(body) as { items?: unknown } | null)?.items;
  } catch {
    return reply({ error: "Not valid JSON" }, 400);
  }
  if (!Array.isArray(items) || !items.length || items.length > MAX_ITEMS) return reply({ error: `Send 1 to ${MAX_ITEMS} items` }, 400);

  const today = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const rows = [];
  for (const [n, raw] of items.entries()) {
    try {
      rows.push(parse(raw, today));
    } catch (e) {
      if (!(e instanceof Bad)) throw e;
      return reply({ error: `Item ${n + 1}: ${e.message}. Nothing was saved.` }, 400);
    }
  }
  try {
    const have = await select<{ id: number }>("watt_items", { scan_date: `eq.${today}`, select: "id", limit: String(MAX_PER_DAY) });
    if (have.length + rows.length > MAX_PER_DAY) return reply({ error: `Daily limit of ${MAX_PER_DAY} items reached. Nothing was saved.` }, 429);
    const saved = await insertNew("watt_items", rows, "scan_date,item_key");
    return reply({ ok: true, saved, already_there: rows.length - saved });
  } catch (e) {
    console.error("watt ingest failed", e);
    return reply({ error: "Couldn't save just now" }, 502);
  }
}

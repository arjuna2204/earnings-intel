"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

/** Client side of buy plans: owner status, the plan list and the shared math (zone, sizing). */

export type PlanStatus = "watching" | "in_zone" | "deadline" | "bought" | "dropped";
export type Plan = {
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
  bought_on: string | null;
  bought_price: number | null;
  closed_on: string | null;
};
export type PlanAlert = { id: number; plan_id: number; kind: "zone" | "deadline"; price: number | null; message: string; created_at: string };
export type Defaults = { default_amount: number; default_dip: number; default_days: number; default_split: "half" | "all" };
type Data = { plans: Plan[]; alerts: PlanAlert[]; defaults: Defaults };

export const OPEN: PlanStatus[] = ["watching", "in_zone", "deadline"];

// ---- owner status: asked once per page load, shared by every component ----
let ownerState: boolean | null = null;
let ownerAsked = false;
const ownerSubs = new Set<() => void>();
function askOwner() {
  if (ownerAsked) return;
  ownerAsked = true;
  fetch("/api/owner", { cache: "no-store" })
    .then((r) => r.json())
    .then((j: { owner?: boolean }) => (ownerState = Boolean(j.owner)))
    .catch(() => (ownerState = false))
    .finally(() => ownerSubs.forEach((f) => f()));
}
export function useOwner(): boolean | null {
  return useSyncExternalStore(
    (cb) => {
      ownerSubs.add(cb);
      askOwner();
      return () => ownerSubs.delete(cb);
    },
    () => ownerState,
    () => null,
  );
}

// ---- plans: fetched on demand; any change refreshes every subscriber ----
let data: Data | null = null;
let loading: Promise<void> | null = null;
const subs = new Set<() => void>();
function load(): Promise<void> {
  loading ??= fetch("/api/plans", { cache: "no-store" })
    .then(async (r) => {
      if (r.ok) data = (await r.json()) as Data;
    })
    .catch(() => {})
    .finally(() => {
      loading = null;
      subs.forEach((f) => f());
    });
  return loading;
}

export function usePlans(enabled: boolean) {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const f = () => tick((n) => n + 1);
    subs.add(f);
    if (!data) load();
    return () => {
      subs.delete(f);
    };
  }, [enabled]);
  const refresh = useCallback(() => load(), []);
  return { data, refresh };
}

export async function planRequest(method: "POST" | "PATCH", body: Record<string, unknown>): Promise<{ ok: boolean; error?: string }> {
  try {
    const r = await fetch("/api/plans", { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const j = (await r.json().catch(() => ({}))) as { error?: string };
    await load();
    return r.ok ? { ok: true } : { ok: false, error: j.error ?? "Something went wrong." };
  } catch {
    return { ok: false, error: "Couldn't reach the site. Try again." };
  }
}

// ---- shared math ----
export const zonePrice = (p: Pick<Plan, "hype_price" | "dip_pct">) => p.hype_price * (1 - p.dip_pct / 100);

/** Dollars and whole shares for one buy. Half-and-half plans buy half when made and half later. */
export function sizing(amount: number | null, split: "half" | "all", price: number | null, second = true) {
  if (!amount || !price) return null;
  const dollars = split === "half" ? amount / 2 : amount;
  return { dollars, shares: Math.floor(dollars / price), label: split === "half" ? (second ? "Second half" : "First half, now") : "All of it" };
}

export const usd = (x: number | null | undefined, cents = true) =>
  x == null ? "—" : `$${x.toLocaleString("en-US", { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0 })}`;
export const pct = (x: number) => `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(1)}%`;
export function shortDay(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T12:00:00Z`);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}
export function daysUntil(iso: string): number {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  return Math.round((Date.parse(`${iso}T12:00:00Z`) - Date.parse(`${today}T12:00:00Z`)) / 864e5);
}
export const STATUS_LABEL: Record<PlanStatus, string> = {
  watching: "Waiting for the dip",
  in_zone: "In buy zone",
  deadline: "Decision day",
  bought: "Bought",
  dropped: "Dropped",
};

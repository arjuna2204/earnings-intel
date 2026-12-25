"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { OPEN, planRequest, sizing, STATUS_LABEL, usd, useOwner, usePlans, zonePrice } from "@/components/plans-client";

/**
 * "Plan a buy" on a company page, for the owner only (nothing renders for anyone else).
 * Sets a buy zone under today's price and a day to decide by, and shows what to buy and when.
 */
export default function PlanButton({ ticker, price }: { ticker: string; price: number | null }) {
  const owner = useOwner();
  const { data } = usePlans(owner === true);
  const [open, setOpen] = useState(false);
  if (owner !== true || !data) return null;
  const plan = data.plans.find((p) => p.ticker === ticker && OPEN.includes(p.status));
  if (plan) {
    return (
      <Link
        href="/my-stocks#plans"
        className={`rounded-full px-4 py-2 text-sm font-semibold ${plan.status === "watching" ? "bg-card hover:bg-card-strong" : "bg-accent/15 text-accent-ink"}`}
        title={`Buy zone ${usd(zonePrice(plan))}, decide by ${plan.deadline}`}
      >
        {STATUS_LABEL[plan.status]}
      </Link>
    );
  }
  return (
    <div className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="rounded-full bg-card px-4 py-2 text-sm font-semibold hover:bg-card-strong">
        Plan a buy
      </button>
      {open && <PlanForm ticker={ticker} price={price} defaults={data.defaults} onClose={() => setOpen(false)} />}
    </div>
  );
}

function PlanForm({
  ticker,
  price,
  defaults,
  onClose,
}: {
  ticker: string;
  price: number | null;
  defaults: { default_amount: number; default_dip: number; default_days: number; default_split: "half" | "all" };
  onClose: () => void;
}) {
  const [dip, setDip] = useState(String(defaults.default_dip));
  const [weeks, setWeeks] = useState(String(Math.round(defaults.default_days / 7)));
  const [amount, setAmount] = useState(String(defaults.default_amount));
  const [split, setSplit] = useState<"half" | "all">(defaults.default_split);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    const onDown = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && onClose();
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [onClose]);

  const d = Number(dip);
  const w = Number(weeks);
  const amt = amount.trim() ? Number(amount) : null;
  const zone = price && d > 0 ? price * (1 - d / 100) : null;
  const first = split === "half" ? sizing(amt, "half", price, false) : null;
  const later = sizing(amt, split, zone, true);
  const decideBy = Number.isFinite(w) && w > 0 ? new Date(now + w * 7 * 864e5).toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "—";

  async function save() {
    setBusy(true);
    setError(null);
    const r = await planRequest("POST", { ticker, dip_pct: d, days: Math.round(w * 7), amount_usd: amt, split, reason });
    setBusy(false);
    if (r.ok) onClose();
    else setError(r.error ?? "Couldn't save the plan.");
  }

  const field = "mt-1 w-full rounded-xl bg-card-strong px-3 py-2 text-[15px] tabular-nums outline-none focus:ring-2 focus:ring-accent";
  return (
    <div ref={box} role="dialog" aria-label={`Plan a buy of ${ticker}`} className="absolute right-0 z-30 mt-2 w-[min(22rem,calc(100vw-2rem))] rounded-2xl border border-border bg-background p-5 shadow-xl">
      <p className="text-[17px] font-semibold">Plan a buy of {ticker}</p>
      <p className="mt-1 text-[13px] text-muted">Today {usd(price)}. You&apos;ll get a Claude notification and an email when it reaches the zone, and on decision day if it never does.</p>
      <div className="mt-4 grid grid-cols-2 gap-3 text-[13px] font-medium">
        <label>
          Buy if it dips (%)
          <input className={field} inputMode="decimal" value={dip} onChange={(e) => setDip(e.target.value)} />
        </label>
        <label>
          Decide within (weeks)
          <input className={field} inputMode="numeric" value={weeks} onChange={(e) => setWeeks(e.target.value)} />
        </label>
        <label>
          Amount ($)
          <input className={field} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="optional" />
        </label>
        <label>
          How to buy
          <select className={field} value={split} onChange={(e) => setSplit(e.target.value === "all" ? "all" : "half")}>
            <option value="half">Half now, half later</option>
            <option value="all">All at the zone</option>
          </select>
        </label>
        <label className="col-span-2">
          Why it caught your eye
          <input className={field} value={reason} maxLength={280} onChange={(e) => setReason(e.target.value)} placeholder="e.g. beat and raised guidance" />
        </label>
      </div>
      <div className="mt-4 rounded-xl bg-card px-3 py-2.5 text-[13px] leading-relaxed">
        <p>
          Buy zone <b className="tabular-nums">{usd(zone)}</b> · decide by <b>{decideBy}</b>
        </p>
        {first && first.shares >= 0 && (
          <p>
            Now: {usd(first.dollars, false)} ≈ {first.shares} share{first.shares === 1 ? "" : "s"}
          </p>
        )}
        {later && (
          <p>
            {split === "half" ? "At the zone or on decision day" : "At the zone"}: {usd(later.dollars, false)} ≈ {later.shares} share{later.shares === 1 ? "" : "s"}
          </p>
        )}
      </div>
      {error && <p className="mt-3 text-[13px] font-medium text-down-ink">{error}</p>}
      <div className="mt-4 flex justify-end gap-2">
        <button type="button" onClick={onClose} className="rounded-full px-4 py-2 text-sm font-semibold hover:bg-card">
          Cancel
        </button>
        <button type="button" disabled={busy || !price || !(d > 0) || !(w > 0)} onClick={save} className="rounded-full bg-foreground px-4 py-2 text-sm font-semibold text-background disabled:opacity-50">
          {busy ? "Saving…" : "Save plan"}
        </button>
      </div>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useState } from "react";
import {
  daysUntil,
  OPEN,
  pct,
  planRequest,
  shortDay,
  sizing,
  STATUS_LABEL,
  usd,
  useOwner,
  usePlans,
  zonePrice,
  type Defaults,
  type Plan,
  type PlanAlert,
} from "@/components/plans-client";

/**
 * The owner's buy plans on My Stocks: new alerts, open plans with how far each is from its zone and
 * its decision day, and a results log that compares what you paid with buying on the planned day.
 * Renders nothing for anyone but the owner.
 */
export default function BuyPlans() {
  const owner = useOwner();
  const { data } = usePlans(owner === true);
  if (owner !== true) return null;
  if (!data) return <div className="skeleton mt-6 h-40" />;
  const open = data.plans.filter((p) => OPEN.includes(p.status));
  const closed = data.plans.filter((p) => !OPEN.includes(p.status));
  return (
    <section id="plans" className="mt-10 scroll-mt-24" aria-labelledby="plans-h">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="plans-h" className="text-[22px]">
          Buy plans
        </h2>
        <Link href="/owner" className="text-[13px] font-medium text-muted hover:text-foreground">
          Only you see this · sign out
        </Link>
      </div>
      <PlanAlerts alerts={data.alerts} plans={data.plans} />
      {open.length ? (
        <ul className="mt-4 divide-y divide-border">
          {open.map((p) => (
            <OpenPlan key={p.id} p={p} />
          ))}
        </ul>
      ) : (
        <div className="mt-4 rounded-2xl bg-card px-6 py-6">
          <p className="font-semibold">No open plans</p>
          <p className="mt-1 max-w-xl text-[15px] text-muted">
            On any company page, tap <b className="text-foreground">Plan a buy</b>. Pick how far it has to dip and when you want to decide by, and Claude will notify and email you for either.
          </p>
        </div>
      )}
      <DefaultsRow d={data.defaults} />
      {closed.length > 0 && <Results plans={closed} />}
    </section>
  );
}

/** Alerts not yet dismissed. Also shown on the home page. */
export function PlanAlerts({ alerts, plans, compact = false }: { alerts: PlanAlert[]; plans: Plan[]; compact?: boolean }) {
  const [hidden, setHidden] = useState<number[]>([]);
  const show = alerts.filter((a) => !hidden.includes(a.id));
  if (!show.length) return null;
  return (
    <div className={`${compact ? "" : "mt-4"} space-y-2`} role="status">
      {show.map((a) => {
        const p = plans.find((x) => x.id === a.plan_id);
        return (
          <div key={a.id} className="flex items-start gap-3 rounded-2xl bg-accent/12 px-4 py-3">
            <span className="mt-0.5 text-[11px] font-bold uppercase tracking-wide text-accent-ink">{a.kind === "zone" ? "Buy zone" : "Decide"}</span>
            <p className="min-w-0 flex-1 text-[14px] leading-relaxed">
              {a.message}
              {p && (
                <>
                  {" "}
                  <Link href={`/c/${p.ticker}`} className="font-semibold text-accent-ink hover:underline">
                    Open {p.ticker}
                  </Link>
                </>
              )}
            </p>
            <button
              type="button"
              onClick={() => {
                setHidden((h) => [...h, a.id]);
                void planRequest("PATCH", { seen: [a.id] });
              }}
              className="shrink-0 rounded-full px-3 py-1 text-[13px] font-semibold hover:bg-card"
            >
              Got it
            </button>
          </div>
        );
      })}
    </div>
  );
}

function OpenPlan({ p }: { p: Plan }) {
  const [busy, setBusy] = useState(false);
  const [buying, setBuying] = useState(false);
  const [paid, setPaid] = useState(p.last_price ? p.last_price.toFixed(2) : "");
  const zone = zonePrice(p);
  const now = p.last_price;
  const toZone = now ? zone / now - 1 : null; // how much further it has to fall
  const left = daysUntil(p.deadline);
  const second = sizing(p.amount_usd, p.split, now, true);
  const first = p.split === "half" ? sizing(p.amount_usd, "half", p.hype_price, false) : null;
  const act = async (body: Record<string, unknown>) => {
    setBusy(true);
    await planRequest("PATCH", { id: p.id, ...body });
    setBusy(false);
  };
  return (
    <li className="py-4">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="flex items-baseline gap-2">
            <Link href={`/c/${p.ticker}`} className="text-[17px] font-bold hover:underline">
              {p.ticker}
            </Link>
            <span className="truncate text-[15px] text-muted">{p.name}</span>
          </p>
          <p className="mt-0.5 text-[13px] text-muted">
            Planned {shortDay(p.created_at)} at {usd(p.hype_price)}
            {p.reason ? ` · ${p.reason}` : ""}
          </p>
        </div>
        <span className={`rounded-full px-3 py-1 text-[13px] font-semibold ${p.status === "watching" ? "bg-card" : "bg-accent/15 text-accent-ink"}`}>{STATUS_LABEL[p.status]}</span>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-[14px] sm:grid-cols-4">
        <div>
          <dt className="text-[12px] text-muted">Now</dt>
          <dd className="font-semibold tabular-nums">
            {usd(now)} {now ? <span className={now >= p.hype_price ? "text-up-ink" : "text-down-ink"}>{pct(now / p.hype_price - 1)}</span> : null}
          </dd>
        </div>
        <div>
          <dt className="text-[12px] text-muted">Buy zone ({p.dip_pct}% dip)</dt>
          <dd className="font-semibold tabular-nums">
            {usd(zone)}{" "}
            {p.zone_hit_on ? (
              <span className="font-medium text-accent-ink">hit {shortDay(p.zone_hit_on)}</span>
            ) : toZone != null ? (
              <span className="font-medium text-muted">{pct(toZone)} away</span>
            ) : null}
          </dd>
        </div>
        <div>
          <dt className="text-[12px] text-muted">Decide by</dt>
          <dd className="font-semibold">
            {shortDay(p.deadline)} <span className="font-medium text-muted">{left > 0 ? `${left} day${left === 1 ? "" : "s"}` : left === 0 ? "today" : "passed"}</span>
          </dd>
        </div>
        <div>
          <dt className="text-[12px] text-muted">{second ? second.label : "Amount"}</dt>
          <dd className="font-semibold tabular-nums">{second ? `${usd(second.dollars, false)} ≈ ${second.shares} sh` : "Not set"}</dd>
        </div>
      </dl>
      {first && (
        <p className="mt-2 text-[13px] text-muted">
          First half when you planned it: {usd(first.dollars, false)} ≈ {first.shares} share{first.shares === 1 ? "" : "s"} at {usd(p.hype_price)}.
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {buying ? (
          <>
            <label className="text-[13px] font-medium">
              Price paid{" "}
              <input
                value={paid}
                onChange={(e) => setPaid(e.target.value)}
                inputMode="decimal"
                className="ml-1 w-24 rounded-lg bg-card-strong px-2 py-1 text-[14px] tabular-nums outline-none focus:ring-2 focus:ring-accent"
              />
            </label>
            <button type="button" disabled={busy} onClick={() => act({ action: "bought", price: Number(paid) || undefined })} className="rounded-full bg-foreground px-3 py-1.5 text-[13px] font-semibold text-background">
              Save
            </button>
            <button type="button" onClick={() => setBuying(false)} className="rounded-full px-3 py-1.5 text-[13px] font-semibold hover:bg-card">
              Cancel
            </button>
          </>
        ) : (
          <>
            <button type="button" disabled={busy} onClick={() => setBuying(true)} className="rounded-full bg-foreground px-3 py-1.5 text-[13px] font-semibold text-background">
              I bought it
            </button>
            {left <= 7 && (
              <button type="button" disabled={busy} onClick={() => act({ action: "edit", deadline: new Date(Date.now() + 14 * 864e5).toISOString().slice(0, 10) })} className="rounded-full bg-card px-3 py-1.5 text-[13px] font-semibold hover:bg-card-strong">
                2 more weeks
              </button>
            )}
            <button type="button" disabled={busy} onClick={() => act({ action: "drop" })} className="rounded-full px-3 py-1.5 text-[13px] font-semibold text-muted hover:bg-card hover:text-foreground">
              Drop it
            </button>
          </>
        )}
      </div>
    </li>
  );
}

function DefaultsRow({ d }: { d: Defaults }) {
  const [editing, setEditing] = useState(false);
  const [v, setV] = useState({ amount: String(d.default_amount), dip: String(d.default_dip), weeks: String(Math.round(d.default_days / 7)), split: d.default_split });
  const field = "w-20 rounded-lg bg-card-strong px-2 py-1 text-[14px] tabular-nums outline-none focus:ring-2 focus:ring-accent";
  if (!editing)
    return (
      <p className="mt-5 text-[13px] text-muted">
        New plans start at a {d.default_dip}% dip, {Math.round(d.default_days / 7)} weeks to decide, {usd(d.default_amount, false)} {d.default_split === "half" ? "split half now, half later" : "all at the zone"}.{" "}
        <button type="button" onClick={() => setEditing(true)} className="font-semibold text-foreground hover:underline">
          Change
        </button>
      </p>
    );
  return (
    <div className="mt-5 flex flex-wrap items-center gap-3 text-[13px] font-medium">
      <label>
        Dip % <input className={field} value={v.dip} onChange={(e) => setV({ ...v, dip: e.target.value })} inputMode="decimal" />
      </label>
      <label>
        Weeks <input className={field} value={v.weeks} onChange={(e) => setV({ ...v, weeks: e.target.value })} inputMode="numeric" />
      </label>
      <label>
        Amount $ <input className={field} value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} inputMode="decimal" />
      </label>
      <select className="rounded-lg bg-card-strong px-2 py-1" value={v.split} onChange={(e) => setV({ ...v, split: e.target.value === "all" ? "all" : "half" })}>
        <option value="half">Half now, half later</option>
        <option value="all">All at the zone</option>
      </select>
      <button
        type="button"
        onClick={async () => {
          await planRequest("PATCH", { defaults: { default_dip: Number(v.dip), default_days: Number(v.weeks) * 7, default_amount: Number(v.amount), default_split: v.split } });
          setEditing(false);
        }}
        className="rounded-full bg-foreground px-3 py-1.5 font-semibold text-background"
      >
        Save
      </button>
    </div>
  );
}

/** What happened to past plans: what you paid vs the planned day's price, and where each stock is now. */
function Results({ plans }: { plans: Plan[] }) {
  const bought = plans.filter((p) => p.status === "bought" && p.bought_price);
  const saved = bought.length ? bought.reduce((s, p) => s + (1 - (p.bought_price as number) / p.hype_price), 0) / bought.length : null;
  return (
    <div className="mt-10">
      <h3 className="text-[17px] font-semibold">Results log</h3>
      <p className="mt-1 text-[13px] text-muted">
        {saved != null
          ? `On average you paid ${pct(-saved).replace("+", "")} ${saved >= 0 ? "less" : "more"} than the price on the day you planned.`
          : "Once you mark plans bought, this shows whether waiting got you a better price."}
      </p>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[34rem] text-left text-[14px] tabular-nums">
          <thead className="text-[12px] text-muted">
            <tr>
              <th className="py-2 font-medium">Stock</th>
              <th className="py-2 font-medium">Planned</th>
              <th className="py-2 font-medium">Zone hit</th>
              <th className="py-2 font-medium">Outcome</th>
              <th className="py-2 text-right font-medium">Now vs planned</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {plans.map((p) => (
              <tr key={p.id}>
                <td className="py-2.5 font-semibold">
                  <Link href={`/c/${p.ticker}`} className="hover:underline">
                    {p.ticker}
                  </Link>
                </td>
                <td className="py-2.5">
                  {usd(p.hype_price)} <span className="text-muted">{shortDay(p.created_at)}</span>
                </td>
                <td className="py-2.5">{p.zone_hit_on ? `${shortDay(p.zone_hit_on)} at ${usd(p.zone_hit_price)}` : <span className="text-muted">never</span>}</td>
                <td className="py-2.5">
                  {p.status === "bought" ? (
                    <>
                      Bought {usd(p.bought_price)}{" "}
                      {p.bought_price ? <span className={p.bought_price <= p.hype_price ? "text-up-ink" : "text-down-ink"}>{pct(p.bought_price / p.hype_price - 1)}</span> : null}
                    </>
                  ) : (
                    <span className="text-muted">Dropped {shortDay(p.closed_on)}</span>
                  )}
                </td>
                <td className="py-2.5 text-right">
                  {p.last_price ? <span className={p.last_price >= p.hype_price ? "text-up-ink" : "text-down-ink"}>{pct(p.last_price / p.hype_price - 1)}</span> : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

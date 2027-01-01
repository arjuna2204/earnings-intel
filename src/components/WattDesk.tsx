"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { shortDay, useOwner } from "@/components/plans-client";

type Idea = {
  id: number;
  scan_date: string;
  ticker: string;
  watt_item_ids: number[];
  direction: "long" | "short" | "avoid";
  score: number;
  rationale: string;
  status: "candidate" | "approved";
  reviewed_at: string | null;
};
type Trade = { call: "buy" | "sell"; in_date: string; in_price: number; last_date: string; last_price: number; result: number; spy: number | null };
type Item = {
  id: number;
  scan_date: string;
  theme: string;
  summary: string;
  tickers: string[];
  source_url: string | null;
  deadline_note: string | null;
  not_scored: Record<string, string>;
  trades: Record<string, Trade>;
};
type Fact = { text: string; url?: string | null };
type Claim = { section: string; text: string; refs: string[] };
type Report = { thesis_id: number; claims: Claim[]; facts: Record<string, Fact> };
type Data = { ideas: Idea[]; items: Item[]; reports: Report[] };

const LABEL = { long: "Long idea", short: "Short idea", avoid: "Nothing to do" };
const SECTIONS: [string, string][] = [
  ["catalyst", "Why now"],
  ["valuation", "Valuation"],
  ["financial_quality", "Financial quality"],
  ["risk", "What could be wrong"],
  ["bottom_line", "Bottom line"],
];
const REPORT_WAIT_MS = 15 * 60 * 1000; // after this, offer to start it again

const button = "rounded-full px-4 py-2 text-[14px] font-semibold disabled:opacity-50";

/** Ideas to review, approved ideas with their reports, and the news behind them. Anyone can read; the buttons are the owner's. */
export default function WattDesk() {
  const owner = useOwner();
  const [data, setData] = useState<Data | null>(null);
  const [loadedAt, setLoadedAt] = useState(0);
  const [error, setError] = useState<string | null>(null);
  // kept here, not in the card: an approved idea moves to another section, and its message must follow
  const [failed, setFailed] = useState<Record<number, string>>({});

  const load = useCallback(
    () =>
      fetch("/api/watt", { cache: "no-store" })
        .then(async (r) => {
          if (!r.ok) throw new Error();
          setData((await r.json()) as Data);
          setLoadedAt(Date.now());
          setError(null);
        })
        .catch(() => setError("Couldn't load the desk. Try again in a minute.")),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const written = new Set(data?.reports.map((r) => r.thesis_id));
  const waiting = (i: Idea) => i.status === "approved" && !written.has(i.id) && loadedAt - Date.parse(i.reviewed_at ?? "") < REPORT_WAIT_MS;
  const anyWaiting = Boolean(data?.ideas.some(waiting));
  useEffect(() => {
    if (!owner || !anyWaiting) return;
    const t = setInterval(() => void load(), 20_000);
    return () => clearInterval(t);
  }, [owner, anyWaiting, load]);

  if (!data) return error ? <p className="mt-6 text-[15px] text-down-ink">{error}</p> : <div className="skeleton mt-8 h-40" />;

  const toReview = data.ideas.filter((i) => i.status === "candidate" && i.direction !== "avoid");
  const nothing = data.ideas.filter((i) => i.status === "candidate" && i.direction === "avoid");
  const approved = data.ideas.filter((i) => i.status === "approved");
  const news = (i: Idea) => data.items.filter((x) => i.watt_item_ids.includes(x.id));

  return (
    <>
      <p className="mt-2 text-[15px] text-muted">
        A screen, not advice: each idea compares one valuation number with similar companies. {owner && "Approving one writes a short cited report (about 2–4 cents). "}Nothing is traded.
      </p>
      {error && (
        <p role="alert" className="mt-4 text-[14px] text-down-ink">
          {error}
        </p>
      )}

      <Section title="To review">
        {toReview.length ? (
          toReview.map((i) => <Review key={i.id} idea={i} news={news(i)} owner={owner === true} error={failed[i.id]} setFailed={setFailed} reload={load} />)
        ) : (
          <p className="rounded-2xl bg-card px-6 py-6 text-[15px] text-muted">No ideas right now. New ones appear after the morning update when the news and the numbers line up.</p>
        )}
      </Section>

      {approved.length > 0 && (
        <Section title="Approved">
          {approved.map((i) => (
            <Approved key={i.id} idea={i} report={data.reports.find((r) => r.thesis_id === i.id)} waiting={waiting(i)} owner={owner === true} error={failed[i.id]} setFailed={setFailed} reload={load} />
          ))}
        </Section>
      )}

      {nothing.length > 0 && (
        <Section title="Checked, nothing to do">
          {nothing.map((i) => (
            <p key={i.id} className="text-[14px] text-muted">
              {i.rationale}
            </p>
          ))}
        </Section>
      )}

      <Trades items={data.items} />
      <NewsList items={data.items} />
    </>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-12">
      <h2 className="text-[22px]">{title}</h2>
      <div className="mt-4 space-y-4">{children}</div>
    </section>
  );
}

const Ticker = ({ t }: { t: string }) => (
  <Link href={`/c/${encodeURIComponent(t)}`} className="font-bold text-foreground hover:underline">
    {t}
  </Link>
);

function Heading({ idea }: { idea: Idea }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-3">
      <p className="text-[17px]">
        <Ticker t={idea.ticker} /> <span className="ml-1 text-[13px] text-muted">News of {shortDay(idea.scan_date)}</span>
      </p>
      <span className="rounded-full bg-card-strong px-3 py-1 text-[13px] font-semibold">{LABEL[idea.direction]}</span>
    </div>
  );
}

type CardProps = { idea: Idea; owner: boolean; error?: string; setFailed: Dispatch<SetStateAction<Record<number, string>>>; reload: () => Promise<void> };

function useAct({ idea: { id }, setFailed, reload }: CardProps) {
  const [busy, setBusy] = useState(false);
  const setError = (e: string) => setFailed((f) => ({ ...f, [id]: e }));
  const act = async (action: "approve" | "reject" | "report") => {
    setBusy(true);
    setError("");
    try {
      const r = await fetch("/api/watt", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, action }) });
      if (!r.ok) setError(((await r.json().catch(() => ({}))) as { error?: string }).error ?? "Something went wrong.");
    } catch {
      setError("Couldn't reach the site. Try again.");
    }
    await reload();
    setBusy(false);
  };
  return { busy, act };
}

function Review({ news, ...card }: CardProps & { news: Item[] }) {
  const { idea, owner, error } = card;
  const { busy, act } = useAct(card);
  return (
    <article className="rounded-2xl bg-card px-6 py-5">
      <Heading idea={idea} />
      <p className="mt-3 text-[15px] leading-relaxed">{idea.rationale}</p>
      {news.map((x) => (
        <p key={x.id} className="mt-2 text-[14px] leading-relaxed text-muted">
          {x.summary} <Source url={x.source_url} />
          {x.deadline_note && <b className="text-foreground"> {x.deadline_note}</b>}
        </p>
      ))}
      {owner && (
        <div className="mt-4 flex gap-2">
          <button type="button" disabled={busy} onClick={() => act("approve")} className={`${button} bg-foreground text-background`}>
            Approve and write report
          </button>
          <button type="button" disabled={busy} onClick={() => act("reject")} className={`${button} bg-card-strong`}>
            Reject
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-3 text-[13px] text-down-ink">
          {error}
        </p>
      )}
    </article>
  );
}

function Approved({ report, waiting, ...card }: CardProps & { report?: Report; waiting: boolean }) {
  const { idea, owner, error } = card;
  const { busy, act } = useAct(card);
  return (
    <article className="rounded-2xl bg-card px-6 py-5">
      <Heading idea={idea} />
      {report ? (
        <ReportView report={report} />
      ) : (
        <>
          <p className="mt-3 text-[15px] leading-relaxed">{idea.rationale}</p>
          {!owner ? (
            <p className="mt-3 text-[14px] text-muted">The report isn&apos;t ready yet.</p>
          ) : waiting && !error ? (
            <p role="status" className="mt-3 text-[14px] text-muted">
              Writing the report. This takes a few minutes; you can close the page.
            </p>
          ) : (
            <button type="button" disabled={busy} onClick={() => act("report")} className={`${button} mt-4 bg-card-strong`}>
              Write the report
            </button>
          )}
        </>
      )}
      {error && (
        <p role="alert" className="mt-3 text-[13px] text-down-ink">
          {error}
        </p>
      )}
    </article>
  );
}

function ReportView({ report }: { report: Report }) {
  return (
    <>
      {SECTIONS.map(([key, title]) => {
        const claims = report.claims.filter((c) => c.section === key);
        if (!claims.length) return null;
        return (
          <div key={key} className="mt-4">
            <h3 className="text-[13px] font-semibold text-muted">{title}</h3>
            {claims.map((c, n) => (
              <p key={n} className="mt-1 text-[15px] leading-relaxed">
                {c.text} <span className="text-[12px] text-muted">[{c.refs.join(", ")}]</span>
              </p>
            ))}
          </div>
        );
      })}
      {!report.claims.length && <p className="mt-3 text-[15px] text-muted">Nothing in this report passed the source check, so there is nothing to show.</p>}
      <details className="mt-5 text-[13px]">
        <summary className="cursor-pointer font-semibold text-muted">Sources</summary>
        <dl className="mt-2 space-y-2">
          {Object.entries(report.facts).map(([k, f]) => (
            <div key={k} className="flex gap-3">
              <dt className="w-7 shrink-0 font-semibold">{k}</dt>
              <dd className="min-w-0 text-muted">
                {f.text} <Source url={f.url} />
              </dd>
            </div>
          ))}
        </dl>
      </details>
    </>
  );
}

const day = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
const pct = (x: number) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(1)}%`;
const tone = (x: number) => (x > 0 ? "text-up-ink" : x < 0 ? "text-down-ink" : "");
const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;

/** What following each piece of news would have done since it was written. */
function Trades({ items }: { items: Item[] }) {
  const [all, setAll] = useState(false);
  // the same call on the same stock and day is one trade, however many stories mentioned it
  const seen = new Map<string, { ticker: string; written: string; t: Trade }>();
  for (const x of items) for (const [ticker, t] of Object.entries(x.trades)) seen.set(`${ticker} ${t.call} ${t.in_date}`, { ticker, written: x.scan_date, t });
  const rows = [...seen.values()].sort((a, b) => b.written.localeCompare(a.written) || a.ticker.localeCompare(b.ticker));
  if (!rows.length) return null;
  const spy = rows.flatMap((r) => (r.t.spy == null ? [] : [r.t.spy]));
  const avg = mean(rows.map((r) => r.t.result));
  return (
    <Section title="If you had traded the news">
      <p className="text-[15px] leading-relaxed">
        {rows.length} trade{rows.length === 1 ? "" : "s"}, {rows.filter((r) => r.t.result > 0).length} ahead so far. The average result is <b className={tone(avg)}>{pct(avg)}</b>
        {spy.length > 0 && <>, against {pct(mean(spy))} for the S&amp;P 500 over the same days</>}.
      </p>
      <p className="text-[13px] leading-relaxed text-muted">
        Each trade goes in at the first market close on or after the day the news was written and is still held. Buy is for good news. Sell is for bad news and means betting against the stock. Dividends are included; trading
        costs are not. What happened before doesn&apos;t predict what happens next.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-left text-[14px] tabular-nums">
          <thead className="text-[13px] text-muted">
            <tr>
              <th className="py-2 pr-3 font-medium">Written</th>
              <th className="py-2 pr-3 font-medium">Stock</th>
              <th className="py-2 pr-3 font-medium">Trade</th>
              <th className="py-2 pr-3 text-right font-medium">Price then</th>
              <th className="py-2 pr-3 text-right font-medium">Latest</th>
              <th className="py-2 pr-3 text-right font-medium">Result</th>
              <th className="py-2 text-right font-medium">S&amp;P 500</th>
            </tr>
          </thead>
          <tbody>
            {(all ? rows : rows.slice(0, 20)).map(({ ticker, written, t }) => (
              <tr key={`${ticker}${t.call}${t.in_date}`} className="border-t border-border">
                <td className="whitespace-nowrap py-2 pr-3">{day(written)}</td>
                <td className="py-2 pr-3">
                  <Ticker t={ticker} />
                </td>
                <td className="py-2 pr-3">{t.call === "buy" ? "Buy" : "Sell"}</td>
                <td className="py-2 pr-3 text-right">${t.in_price.toFixed(2)}</td>
                <td className="py-2 pr-3 text-right" title={`Close on ${day(t.last_date)}`}>
                  ${t.last_price.toFixed(2)}
                </td>
                <td className={`py-2 pr-3 text-right font-semibold ${tone(t.result)}`}>{pct(t.result)}</td>
                <td className="py-2 text-right text-muted">{t.spy == null ? "–" : pct(t.spy)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 20 && !all && <More n={rows.length} what="trades" onClick={() => setAll(true)} />}
    </Section>
  );
}

const More = ({ n, what, onClick }: { n: number; what: string; onClick: () => void }) => (
  <button type="button" onClick={onClick} className={`${button} bg-card-strong`}>
    Show all {n} {what}
  </button>
);

function NewsList({ items }: { items: Item[] }) {
  const [all, setAll] = useState(false);
  return (
    <Section title="News">
      {items.length ? (all ? items : items.slice(0, 20)).map((x) => <News key={x.id} item={x} />) : <p className="text-[15px] text-muted">No news has come in from the research scan yet.</p>}
      {items.length > 20 && !all && <More n={items.length} what="stories" onClick={() => setAll(true)} />}
    </Section>
  );
}

function News({ item }: { item: Item }) {
  const skipped = Object.entries(item.not_scored);
  return (
    <article className="border-t border-border pt-4 text-[14px] leading-relaxed">
      <p className="text-[13px] text-muted">
        {day(item.scan_date)} · {item.theme}
      </p>
      <p className="mt-1">
        {item.summary} <Source url={item.source_url} />
        {item.deadline_note && <b> {item.deadline_note}</b>}
      </p>
      {Object.entries(item.trades).map(([t, r]) => (
        <p key={t} className="mt-1 text-[13px]">
          {r.call === "buy" ? "Buying" : "Selling"} <Ticker t={t} /> on this: <b className={tone(r.result)}>{pct(r.result)}</b> <span className="text-muted">so far</span>
        </p>
      ))}
      {skipped.map(([t, why]) => (
        <p key={t} className="mt-1 text-[13px] text-muted">
          <Ticker t={t} /> not scored: {why}.
        </p>
      ))}
    </article>
  );
}

/** News links come from a web scan: only ever link to ordinary web addresses. */
function Source({ url }: { url?: string | null }) {
  if (!url || !/^https?:\/\//i.test(url)) return null;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent-ink hover:underline">
      Source
    </a>
  );
}

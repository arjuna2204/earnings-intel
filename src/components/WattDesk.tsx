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
type Item = {
  id: number;
  scan_date: string;
  theme: string;
  summary: string;
  tickers: string[];
  source_url: string | null;
  deadline_note: string | null;
  not_scored: Record<string, string>;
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

/** Ideas to review, approved ideas with their reports, and the news behind them. Owner only. */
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
    if (owner) void load();
  }, [owner, load]);

  const written = new Set(data?.reports.map((r) => r.thesis_id));
  const waiting = (i: Idea) => i.status === "approved" && !written.has(i.id) && loadedAt - Date.parse(i.reviewed_at ?? "") < REPORT_WAIT_MS;
  const anyWaiting = Boolean(data?.ideas.some(waiting));
  useEffect(() => {
    if (!anyWaiting) return;
    const t = setInterval(() => void load(), 20_000);
    return () => clearInterval(t);
  }, [anyWaiting, load]);

  if (owner === null) return <div className="skeleton mt-8 h-40" />;
  if (!owner)
    return (
      <p className="mt-4 text-[15px] text-muted">
        This page is private.{" "}
        <Link href="/owner" className="font-semibold text-foreground hover:underline">
          Unlock this browser
        </Link>
      </p>
    );
  if (!data) return error ? <p className="mt-6 text-[15px] text-down-ink">{error}</p> : <div className="skeleton mt-8 h-40" />;

  const toReview = data.ideas.filter((i) => i.status === "candidate" && i.direction !== "avoid");
  const nothing = data.ideas.filter((i) => i.status === "candidate" && i.direction === "avoid");
  const approved = data.ideas.filter((i) => i.status === "approved");
  const news = (i: Idea) => data.items.filter((x) => i.watt_item_ids.includes(x.id));

  return (
    <>
      <p className="mt-2 text-[15px] text-muted">
        A screen, not advice: each idea compares one valuation number with similar companies. Approving one writes a short cited report (about 2–4 cents). Nothing is traded.
      </p>
      {error && (
        <p role="alert" className="mt-4 text-[14px] text-down-ink">
          {error}
        </p>
      )}

      <Section title="To review">
        {toReview.length ? (
          toReview.map((i) => <Review key={i.id} idea={i} news={news(i)} error={failed[i.id]} setFailed={setFailed} reload={load} />)
        ) : (
          <p className="rounded-2xl bg-card px-6 py-6 text-[15px] text-muted">No ideas right now. New ones appear after the morning update when the news and the numbers line up.</p>
        )}
      </Section>

      {approved.length > 0 && (
        <Section title="Approved">
          {approved.map((i) => (
            <Approved key={i.id} idea={i} report={data.reports.find((r) => r.thesis_id === i.id)} waiting={waiting(i)} error={failed[i.id]} setFailed={setFailed} reload={load} />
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

      <Section title="News from the last two weeks">
        {data.items.length ? data.items.map((x) => <News key={x.id} item={x} />) : <p className="text-[15px] text-muted">No news has come in from the research scan yet.</p>}
      </Section>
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

type CardProps = { idea: Idea; error?: string; setFailed: Dispatch<SetStateAction<Record<number, string>>>; reload: () => Promise<void> };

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
  const { idea, error } = card;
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
      <div className="mt-4 flex gap-2">
        <button type="button" disabled={busy} onClick={() => act("approve")} className={`${button} bg-foreground text-background`}>
          Approve and write report
        </button>
        <button type="button" disabled={busy} onClick={() => act("reject")} className={`${button} bg-card-strong`}>
          Reject
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-[13px] text-down-ink">
          {error}
        </p>
      )}
    </article>
  );
}

function Approved({ report, waiting, ...card }: CardProps & { report?: Report; waiting: boolean }) {
  const { idea, error } = card;
  const { busy, act } = useAct(card);
  return (
    <article className="rounded-2xl bg-card px-6 py-5">
      <Heading idea={idea} />
      {report ? (
        <ReportView report={report} />
      ) : (
        <>
          <p className="mt-3 text-[15px] leading-relaxed">{idea.rationale}</p>
          {waiting && !error ? (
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

function News({ item }: { item: Item }) {
  const skipped = Object.entries(item.not_scored);
  return (
    <article className="border-t border-border pt-4 text-[14px] leading-relaxed">
      <p className="text-[13px] text-muted">
        {shortDay(item.scan_date)} · {item.theme}
      </p>
      <p className="mt-1">
        {item.summary} <Source url={item.source_url} />
        {item.deadline_note && <b> {item.deadline_note}</b>}
      </p>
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

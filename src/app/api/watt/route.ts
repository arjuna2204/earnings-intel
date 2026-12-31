import type { NextRequest } from "next/server";
import { select, update } from "@/lib/db";
import { dispatchPipeline } from "@/lib/github";
import { isOwner } from "@/lib/owner";

const NO_STORE = { "Cache-Control": "private, no-store" };
const fail = (error: string, status: number) => Response.json({ error }, { status, headers: NO_STORE });

/** The owner's Watt Street desk: ideas to review, approved ones with their reports, and recent news. */
export async function GET(req: NextRequest) {
  if (!(await isOwner(req))) return fail("Owner only", 401);
  const since = new Date(Date.now() - 14 * 864e5).toISOString().slice(0, 10);
  const [ideas, items] = await Promise.all([
    select<{ id: number; score: unknown; status: string }>("theses", {
      status: "in.(candidate,approved)",
      select: "id,scan_date,ticker,watt_item_ids,direction,score,rationale,status,reviewed_at",
      order: "scan_date.desc,score.desc",
      limit: "100",
    }),
    select<Record<string, unknown>>("watt_items", {
      scan_date: `gte.${since}`,
      select: "id,scan_date,theme,summary,tickers,source_url,deadline_note,not_scored",
      order: "scan_date.desc,id.desc",
      limit: "100",
    }),
  ]);
  const approved = ideas.filter((i) => i.status === "approved").map((i) => i.id);
  const reports = approved.length
    ? await select<Record<string, unknown>>("watt_reports", { thesis_id: `in.(${approved.join(",")})`, select: "thesis_id,claims,facts,created_at" })
    : [];
  return Response.json({ ideas: ideas.map((i) => ({ ...i, score: Number(i.score) })), items, reports }, { headers: NO_STORE });
}

/**
 * { id, action: "approve" | "reject" } reviews an idea once; { id, action: "report" } asks again for a
 * report that never arrived. Approving starts the report (AI, 2-4 cents). Nothing here places a trade.
 */
export async function PATCH(req: NextRequest) {
  if (!(await isOwner(req))) return fail("Owner only", 401);
  const b = (await req.json().catch(() => null)) as { id?: unknown; action?: unknown } | null;
  const id = b?.id;
  const action = b?.action;
  if (typeof id !== "number" || !Number.isSafeInteger(id) || id < 1) return fail("Missing idea", 400);
  if (action !== "approve" && action !== "reject" && action !== "report") return fail("Unknown action", 400);

  const find = () => select<{ status: string; direction: string }>("theses", { id: `eq.${id}`, select: "status,direction" });
  const [idea] = await find();
  if (!idea) return fail("No such idea", 404);
  if (action === "report") {
    if (idea.status !== "approved") return fail("Approve the idea first.", 409);
  } else {
    if (idea.status !== "candidate") return fail("This idea was already reviewed or has expired.", 409);
    if (action === "approve" && idea.direction === "avoid") return fail("There's no idea to approve here.", 409);
    // matched on status too, so two clicks (or the nightly scoring) can't both change it
    await update("theses", { id, status: "candidate" }, { status: action === "approve" ? "approved" : "rejected", reviewed_at: new Date().toISOString() });
    if (action === "reject") return Response.json({ ok: true }, { headers: NO_STORE });
    if ((await find())[0]?.status !== "approved") return fail("This idea was already reviewed or has expired.", 409);
  }
  try {
    await dispatchPipeline({ command: "watt-report", thesis_id: id });
  } catch (e) {
    console.error("watt-report didn't start", e);
    return fail("Approved, but the report didn't start. Use “Write the report” to try again.", 502);
  }
  return Response.json({ ok: true }, { headers: NO_STORE });
}

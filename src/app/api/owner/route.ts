import { NextResponse, type NextRequest } from "next/server";
import { cookieOptions, isOwner, OWNER_COOKIE, unlock } from "@/lib/owner";
import { allow, tooMany } from "@/lib/rate-limit";

/** Whether this browser is unlocked as the owner (shows buy plans). */
export async function GET(req: NextRequest) {
  return Response.json({ owner: await isOwner(req) }, { headers: { "Cache-Control": "private, no-store" } });
}

/** Unlock with the owner passcode; 10 tries an hour per connection. */
export async function POST(req: NextRequest) {
  if (!(await allow(req, "unlock"))) return tooMany();
  const body = (await req.json().catch(() => ({}))) as { passcode?: unknown };
  const cookie = typeof body.passcode === "string" ? await unlock(body.passcode) : null;
  if (!cookie) return Response.json({ error: "That passcode isn't right." }, { status: 401 });
  const res = NextResponse.json({ owner: true });
  res.cookies.set(OWNER_COOKIE, cookie, cookieOptions);
  return res;
}

/** Sign this browser out. */
export async function DELETE() {
  const res = NextResponse.json({ owner: false });
  res.cookies.delete(OWNER_COOKIE);
  return res;
}

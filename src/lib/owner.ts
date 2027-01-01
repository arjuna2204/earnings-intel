import "server-only";
import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import type { NextRequest } from "next/server";
import { select } from "@/lib/db";

/**
 * The site has no accounts. Buy plans belong to the owner alone, unlocked with a passcode whose
 * salted hash lives in plan_settings (never in code). A correct passcode sets an httpOnly cookie
 * derived from that hash, so changing the passcode signs every browser out.
 */

export const OWNER_COOKIE = "ei_owner";

type Secret = { owner_key_hash: string | null; owner_key_salt: string | null };

async function secret(): Promise<Secret | null> {
  const rows = await select<Secret>("plan_settings", { id: "eq.1", select: "owner_key_hash,owner_key_salt" });
  return rows[0]?.owner_key_hash && rows[0]?.owner_key_salt ? rows[0] : null;
}

/** Compares two secrets without leaking, through timing, how much of a guess was right. */
export function same(a: string, b: string): boolean {
  const x = Buffer.from(a);
  const y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
}

function token(s: Secret): string {
  return createHmac("sha256", s.owner_key_hash ?? "").update("ei-owner-v1").digest("hex");
}

/** The cookie value for a correct passcode, or null. */
export async function unlock(passcode: string): Promise<string | null> {
  const s = await secret();
  if (!s || !passcode) return null;
  const h = createHash("sha256").update(`${s.owner_key_salt}${passcode.trim().toLowerCase()}`).digest("hex");
  return same(h, s.owner_key_hash ?? "") ? token(s) : null;
}

export async function isOwner(req: NextRequest): Promise<boolean> {
  const c = req.cookies.get(OWNER_COOKIE)?.value;
  if (!c) return false;
  try {
    const s = await secret();
    return Boolean(s && same(c, token(s)));
  } catch {
    return false;
  }
}

export const cookieOptions = { httpOnly: true, secure: true, sameSite: "lax" as const, path: "/", maxAge: 60 * 60 * 24 * 365 };

"use client";

import Link from "next/link";
import { useState } from "react";
import { useOwner } from "@/components/plans-client";

export default function OwnerUnlock() {
  const owner = useOwner();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (owner === null) return <div className="skeleton mt-8 h-24" />;
  if (owner) {
    return (
      <div className="mt-8 rounded-2xl bg-card px-5 py-5">
        <p className="font-semibold">This browser is unlocked.</p>
        <p className="mt-1 text-[14px] text-muted">
          Your buy plans are on{" "}
          <Link href="/my-stocks#plans" className="font-semibold text-foreground hover:underline">
            My stocks
          </Link>
          , and <b className="text-foreground">Plan a buy</b> shows on every company page. Your energy ideas are on the{" "}
          <Link href="/watt" className="font-semibold text-foreground hover:underline">
            Watt Street desk
          </Link>
          .
        </p>
        <button
          type="button"
          onClick={async () => {
            await fetch("/api/owner", { method: "DELETE" });
            window.location.reload();
          }}
          className="mt-4 rounded-full bg-card-strong px-4 py-2 text-sm font-semibold"
        >
          Sign out of this browser
        </button>
      </div>
    );
  }
  return (
    <form
      className="mt-8"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const r = await fetch("/api/owner", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ passcode: code }) });
        if (r.ok) window.location.replace(new URL("/my-stocks#plans", window.location.origin).href);
        else {
          const j = (await r.json().catch(() => ({}))) as { error?: string };
          setError(j.error ?? "Couldn't unlock.");
          setBusy(false);
        }
      }}
    >
      <label className="block text-[13px] font-medium">
        Passcode
        <input
          value={code}
          onChange={(e) => setCode(e.target.value)}
          type="password"
          autoComplete="current-password"
          className="mt-1 w-full rounded-xl bg-card px-3 py-2.5 text-[16px] outline-none focus:ring-2 focus:ring-accent"
        />
      </label>
      {error && <p className="mt-2 text-[13px] font-medium text-down-ink">{error}</p>}
      <button type="submit" disabled={busy || !code.trim()} className="mt-4 rounded-full bg-foreground px-5 py-2.5 text-sm font-semibold text-background disabled:opacity-50">
        {busy ? "Checking…" : "Unlock"}
      </button>
    </form>
  );
}

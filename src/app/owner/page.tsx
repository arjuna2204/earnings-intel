import type { Metadata } from "next";
import OwnerUnlock from "@/components/OwnerUnlock";

export const metadata: Metadata = { title: "Owner", robots: { index: false, follow: false } };

/** Unlocks buy plans in this browser. Not linked from the site. */
export default function OwnerPage() {
  return (
    <main className="mx-auto w-full max-w-md flex-1 px-4 pb-20 pt-16">
      <h1 className="text-[32px] tracking-tight">Owner</h1>
      <p className="mt-2 text-[15px] text-muted">Unlocks your buy plans and Watt Street desk in this browser.</p>
      <OwnerUnlock />
    </main>
  );
}

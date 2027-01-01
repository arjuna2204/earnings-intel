import type { Metadata } from "next";
import WattDesk from "@/components/WattDesk";

export const metadata: Metadata = { title: "Watt Street desk", robots: { index: false, follow: false } };

/** Anyone with the link can read it; only the owner can approve or reject. Not in the menu or search engines. */
export default function WattPage() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 px-4 pb-20 pt-8 sm:pt-12">
      <h1 className="text-[32px] tracking-tight sm:text-[40px]">Watt Street desk</h1>
      <WattDesk />
    </main>
  );
}

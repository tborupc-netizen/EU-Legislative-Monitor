import Link from "next/link";

import { BrandTile } from "@/components/brand-mark";

export function AccountPanel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="grid min-h-svh place-items-center bg-sidebar px-5">
      <section className="panel w-full max-w-sm space-y-4 p-7">
        <BrandTile />
        <h1>{title}</h1>
        {children}
        <Link className="inline-block text-sm underline" href="/login">Til login</Link>
      </section>
    </main>
  );
}

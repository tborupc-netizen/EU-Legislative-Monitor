import { getClient } from "@/lib/server";
import { rows } from "@/lib/format";
import { ChangesList } from "@/components/overview";
import Link from "next/link";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ side?: string }>;
}) {
  const n = Math.min(
    100000,
    Math.max(1, parseInt((await searchParams).side ?? "1") || 1),
  );
  const db = await getClient();
  const changes = rows(
    await db
      .from("monitor_recent_changes")
      .select("*")
      .order("observed", { ascending: false })
      .order("source_row", { ascending: false })
      .order("case_id")
      .range((n - 1) * 30, n * 30),
  );
  return (
    <>
      <h1>Seneste ændringer</h1>
      <section className="panel">
        <ChangesList changes={changes.slice(0, 30)} />
      </section>
      <nav className="flex gap-4">
        {n > 1 && <Link href={"?side=" + (n - 1)}>Forrige side</Link>}
        {changes.length > 30 && (
          <Link href={"?side=" + (n + 1)}>Næste side</Link>
        )}
      </nav>
    </>
  );
}

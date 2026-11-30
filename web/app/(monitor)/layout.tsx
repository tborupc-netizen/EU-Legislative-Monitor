import { session } from "@/lib/server";
import { rows, caseName } from "@/lib/format";
import { Shell } from "@/components/shell";
export const dynamic = "force-dynamic";
export default async function Layout({
  children,
}: {
  children: React.ReactNode;
}) {
  const { db, user } = await session();
  const cases = rows(
    await db
      .from("monitor_my_cases")
      .select("case_id,short_title")
      .order("case_id"),
  );
  return (
    <Shell
      email={user.email ?? "Bruger"}
      items={cases.flatMap((c) =>
        c.case_id
          ? [{ id: c.case_id, name: caseName(c.case_id, c.short_title) }]
          : [],
      )}
    >
      {children}
    </Shell>
  );
}

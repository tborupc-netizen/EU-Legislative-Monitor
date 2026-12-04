import { cookies } from "next/headers";
import { session } from "@/lib/server";
import { myCases } from "@/lib/data";
import { START_CASE, caseLabel } from "@/lib/format";
import { Shell } from "@/components/shell";
export const dynamic = "force-dynamic";
export default async function Layout({
  children,
}: {
  children: React.ReactNode;
}) {
  const [{ user }, cases, jar] = await Promise.all([
    session(),
    myCases(),
    cookies(),
  ]);
  return (
    <Shell
      email={user.email ?? "Bruger"}
      start={jar.get(START_CASE)?.value}
      items={cases.flatMap((c) =>
        c.case_id ? [{ id: c.case_id, name: caseLabel(c.case_id, c) }] : [],
      )}
    >
      {children}
    </Shell>
  );
}

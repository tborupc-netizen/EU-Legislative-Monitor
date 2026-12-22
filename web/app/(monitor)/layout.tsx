import { cookies } from "next/headers";
import { optionalSession } from "@/lib/server";
import { caseNames } from "@/lib/data";
import { START_CASE, caseLabel } from "@/lib/format";
import { Shell } from "@/components/shell";
export const dynamic = "force-dynamic";

export default async function Layout({
  children,
}: {
  children: React.ReactNode;
}) {
  const identity = await optionalSession();
  if (!identity) return <Shell>{children}</Shell>;

  const { user } = identity;
  const [cases, jar] = await Promise.all([caseNames(), cookies()]);
  return (
    <Shell
      account={{
        email: user.email ?? "Bruger",
        start: jar.get(START_CASE)?.value,
        items: cases.flatMap((c) =>
          c.case_id ? [{ id: c.case_id, name: caseLabel(c.case_id, c) }] : [],
        ),
      }}
    >
      {children}
    </Shell>
  );
}

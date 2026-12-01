import { session } from "@/lib/server";
import { myCases } from "@/lib/data";
import { caseName } from "@/lib/format";
import { Shell } from "@/components/shell";
export const dynamic = "force-dynamic";
export default async function Layout({
  children,
}: {
  children: React.ReactNode;
}) {
  const [{ user }, cases] = await Promise.all([session(), myCases()]);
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

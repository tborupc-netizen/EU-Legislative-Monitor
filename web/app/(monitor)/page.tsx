import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { optionalSession } from "@/lib/server";
import { Overview } from "@/components/overview";
import { caseNames } from "@/lib/data";
import { START_CASE, caseUrl } from "@/lib/format";

/** Opens the user's chosen start case directly; "Mine sager" (/sager) always shows every case. */
export default async function Page() {
  if (!(await optionalSession())) {
    return (
      <section className="panel max-w-xl space-y-4 p-6">
        <h1>Velkommen til TrackEU</h1>
        <Button asChild><Link href="/login">Log ind</Link></Button>
      </section>
    );
  }

  const [jar, cases] = await Promise.all([cookies(), caseNames()]);
  const start = jar.get(START_CASE)?.value;
  if (start && cases.some((c) => c.case_id === start)) redirect(caseUrl(start));
  return <Overview />;
}

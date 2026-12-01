import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Overview } from "@/components/overview";
import { myCases } from "@/lib/data";
import { START_CASE, caseUrl } from "@/lib/format";

/** Opens the user's chosen start case directly; "Mine sager" (/sager) always shows every case. */
export default async function Page() {
  const [jar, cases] = await Promise.all([cookies(), myCases()]);
  const start = jar.get(START_CASE)?.value;
  if (start && cases.some((c) => c.case_id === start)) redirect(caseUrl(start));
  return <Overview />;
}

import { CaseList } from "@/components/overview";
import { getClient } from "@/lib/server";
import { rows } from "@/lib/format";
import Link from "next/link";
import { Button } from "@/components/ui/button";
export default async function Page() {
  const db = await getClient();
  return (
    <>
      <div className="flex flex-wrap justify-between gap-3">
        <h1>Mine lovgivningssager</h1>
        <Button asChild>
          <Link href="/tilfoej">Tilføj lovgivningssag</Link>
        </Button>
      </div>
      <CaseList
        cases={rows(
          await db.from("monitor_my_cases").select("*").order("case_id"),
        )}
      />
    </>
  );
}

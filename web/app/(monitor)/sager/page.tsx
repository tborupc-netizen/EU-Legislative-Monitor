import { CaseList } from "@/components/overview";
import { myCases } from "@/lib/data";
import Link from "next/link";
import { Button } from "@/components/ui/button";
export default async function Page() {
  const cases = await myCases();
  return (
    <>
      <div className="flex flex-wrap justify-between gap-3">
        <h1>Mine lovgivningssager</h1>
        <Button asChild>
          <Link href="/tilfoej">Tilføj lovgivningssag</Link>
        </Button>
      </div>
      <CaseList cases={cases} />
    </>
  );
}

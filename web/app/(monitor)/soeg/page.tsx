import { Search } from "@/components/search";
import { cleanParams } from "@/lib/format";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return (
    <>
      <h1>Søgning</h1>
      <Search params={cleanParams(await searchParams)} />
    </>
  );
}

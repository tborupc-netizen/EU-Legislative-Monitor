import { Meetings } from "@/components/meetings";
import { cleanParams } from "@/lib/format";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return (
    <>
      <h1>Alle møder</h1>
      <Meetings params={cleanParams(await searchParams)} />
    </>
  );
}

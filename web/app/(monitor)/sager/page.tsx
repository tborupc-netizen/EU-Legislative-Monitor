import { Overview } from "@/components/overview";

/** "Mine sager": every followed case; ?lukket= shows the result of "Luk sag". */
export default function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <Overview searchParams={searchParams} />;
}

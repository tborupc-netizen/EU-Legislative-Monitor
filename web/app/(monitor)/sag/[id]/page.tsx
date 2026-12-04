import Link from "next/link";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { LinkPending } from "@/components/link-pending";
import { getClient } from "@/lib/server";
import { casePhases } from "@/lib/data";
import {
  START_CASE,
  caseUrl,
  cleanParams,
  dateTime,
  todayIso,
} from "@/lib/format";
import { TopbarEnd } from "@/components/topbar";
import { Database } from "lucide-react";
import { Documents } from "@/components/documents";
import { Meetings } from "@/components/meetings";
import { Coverage } from "@/components/coverage";
import { CaseHeader } from "@/components/case-header";
import { blockHeading, bodiesOf } from "@/lib/meeting-blocks";

const tabs = {
  dokumenter: "Dokumenter",
  moeder: "Møder",
  datakilder: "Kildestatus",
} as const;
/** The tabs in the header; "Kildestatus" is linked at the bottom of the page instead. */
const headerTabs = ["dokumenter", "moeder"] as const;

export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  let id: string;
  try {
    id = decodeURIComponent((await params).id);
  } catch {
    notFound();
  }
  if (!/^[0-9]{4}\/[0-9]{4}\([A-Z]{2,5}\)$/.test(id)) notFound();
  const p = cleanParams(await searchParams);
  const tab = (
    Object.hasOwn(tabs, p.fane ?? "") ? p.fane : "dokumenter"
  ) as keyof typeof tabs;
  const db = await getClient();
  const [caseRow, next, documents, meetings, jar, watch, closure, others] =
    await Promise.all([
      db.from("monitor_cases").select("*").eq("case_id", id).maybeSingle(),
      // The next confirmed meeting date, from the same consolidated blocks as the meeting tab.
      db
        .from("monitor_next_meetings")
        .select("block_id,meeting_date,bodies,meeting_evidence")
        .eq("case_id", id)
        .limit(1),
      db
        .from("monitor_documents")
        .select("base_id", { count: "exact", head: true })
        .eq("case_id", id),
      // The meeting tab lists the confirmed dates by default.
      db
        .from("monitor_meeting_blocks")
        .select("block_id", { count: "exact", head: true })
        .eq("case_id", id)
        .eq("confidence", "confirmed"),
      cookies(),
      // Only the user's own watch is visible (RLS): it decides whether "Luk sag" is offered.
      db
        .from("monitor_watches")
        .select("case_id")
        .eq("case_id", id)
        .maybeSingle(),
      db
        .from("monitor_case_closures")
        .select("status")
        .eq("case_id", id)
        .maybeSingle(),
      // Whether others follow the case: "Luk sag" then only removes it from the user's overview.
      db.rpc("monitor_case_followed_by_others", { p_case: id }),
    ]);
  if (caseRow.error) throw Error("Sagen kunne ikke hentes");
  const c = caseRow.data;
  if (!c) notFound();
  const phase = (await casePhases([c])).get(id) ?? null;
  const today = todayIso();
  const block = next.data?.[0];
  const counts: Partial<Record<keyof typeof tabs, number | null>> = {
    dokumenter: documents.count,
    moeder: meetings.count,
  };
  return (
    <>
      <CaseHeader
        id={id}
        c={c}
        phase={phase}
        today={today}
        isStart={jar.get(START_CASE)?.value === id}
        follows={Boolean(watch.data)}
        shared={others.error ? null : others.data}
        closing={closure.data?.status === "pending"}
        closeError={p.luk}
      >
        <nav className="tabs" aria-label="Sagens faner">
          {headerTabs.map((k) => {
            const n = counts[k];
            return (
              <Link
                key={k}
                href={caseUrl(id, k)}
                aria-current={tab === k ? "page" : undefined}
                className="inline-flex items-center gap-1.5"
              >
                {tabs[k]}
                {typeof n === "number" && (
                  <span className="font-normal text-faint">{n}</span>
                )}
                <LinkPending className="ml-0" />
              </Link>
            );
          })}
        </nav>
      </CaseHeader>
      <TopbarEnd>Opdateret {dateTime(c.last_success)}</TopbarEnd>
      <div className="space-y-6 px-4 pt-6 pb-10 md:px-10">
        {tab === "moeder" ? (
          <Meetings caseId={id} params={p} today={today} />
        ) : tab === "datakilder" ? (
          <Coverage caseId={id} />
        ) : (
          <Documents
            caseId={id}
            initialDocument={p.dokument}
            today={today}
            next={
              block?.meeting_date
                ? {
                    block: block.block_id,
                    date: block.meeting_date,
                    ...blockHeading(bodiesOf(block.bodies)),
                  }
                : null
            }
          />
        )}
        <footer className="flex border-t pt-4">
          <Link
            href={caseUrl(id, "datakilder")}
            aria-current={tab === "datakilder" ? "page" : undefined}
            className="inline-flex items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground hover:underline aria-[current=page]:font-medium aria-[current=page]:text-foreground"
          >
            <Database className="size-3.5" aria-hidden="true" />
            {tabs.datakilder}
            <LinkPending className="ml-0" />
          </Link>
        </footer>
      </div>
    </>
  );
}

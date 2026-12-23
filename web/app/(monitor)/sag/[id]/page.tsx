import { NavLink } from "@/components/nav-link";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { LinkPending } from "@/components/link-pending";
import { getClient } from "@/lib/server";
import { shared } from "@/lib/corpus";
import { caseBlocks, phaseEvents, phaseFor } from "@/lib/data";
import {
  START_CASE,
  caseUrl,
  cleanParams,
  dateTime,
  todayIso,
} from "@/lib/format";
import { TopbarEnd } from "@/components/topbar";
import { Database } from "lucide-react";
import { documentGroups } from "@/lib/documents";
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
  const [c, blocks, events, jar, watch, closure, others, documentData] =
    await Promise.all([
      shared("case", id, async (corpus, skip) => {
        const { data, error } = await corpus
          .from("monitor_cases")
          .select("title,short_title,details,last_success,document_count")
          .eq("case_id", id)
          .maybeSingle();
        if (error) throw Error("Sagen kunne ikke hentes");
        if (!data) skip();
        return data;
      }),
      caseBlocks(id),
      phaseEvents([id]),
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
      tab === "dokumenter" ? documentGroups(id) : null,
    ]);
  if (!c) notFound();
  const confirmed = blocks.filter((m) => m.confidence === "confirmed");
  const phase = phaseFor(c.details, events, confirmed);
  const today = todayIso();
  // caseBlocks is ordered identically to monitor_next_meetings within a case.
  const block = confirmed.find((m) => m.timing === "upcoming_or_today");
  const counts: Partial<Record<keyof typeof tabs, number | null>> = {
    dokumenter: c.document_count,
    moeder: confirmed.length,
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
              <NavLink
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
              </NavLink>
            );
          })}
        </nav>
      </CaseHeader>
      <TopbarEnd>Opdateret {dateTime(c.last_success)}</TopbarEnd>
      <div className="space-y-6 pt-6 pb-10">
        {tab === "moeder" ? (
          <Meetings caseId={id} params={p} today={today} />
        ) : tab === "datakilder" ? (
          <Coverage caseId={id} />
        ) : documentData ? (
          <Documents
            caseId={id}
            data={documentData}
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
        ) : null}
        <footer className="flex border-t pt-4">
          <NavLink
            href={caseUrl(id, "datakilder")}
            aria-current={tab === "datakilder" ? "page" : undefined}
            className="inline-flex items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground hover:underline aria-[current=page]:font-medium aria-[current=page]:text-foreground"
          >
            <Database className="size-3.5" aria-hidden="true" />
            {tabs.datakilder}
            <LinkPending className="ml-0" />
          </NavLink>
        </footer>
      </div>
    </>
  );
}

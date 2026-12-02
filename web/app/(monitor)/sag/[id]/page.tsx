import Link from "next/link";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { LinkPending } from "@/components/link-pending";
import { getClient } from "@/lib/server";
import { START_CASE, caseUrl, cleanParams, recentSince } from "@/lib/format";
import { Documents } from "@/components/documents";
import { Meetings } from "@/components/meetings";
import { Coverage } from "@/components/coverage";
import { CaseHeader } from "@/components/case-header";
import { nextMeeting } from "@/lib/meeting-blocks";

const tabs = {
  dokumenter: "Dokumenter",
  moeder: "Møder",
  datakilder: "Kildestatus",
} as const;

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
  const since = recentSince();
  const [caseRow, next, documents, fresh, jar] = await Promise.all([
    db.from("monitor_cases").select("*").eq("case_id", id).maybeSingle(),
    // The next confirmed meeting date, from the same consolidated blocks as the meeting tab.
    db
      .from("monitor_meeting_blocks")
      .select("meeting_date,bodies,meeting_evidence")
      .eq("case_id", id)
      .eq("confidence", "confirmed")
      .eq("timing", "upcoming_or_today")
      .order("meeting_date")
      .limit(1),
    db
      .from("monitor_documents")
      .select("base_id", { count: "exact", head: true })
      .eq("case_id", id),
    db
      .from("monitor_recent_changes")
      .select("subject_key")
      .eq("case_id", id)
      .in("event_type", [
        "new_document",
        "new_version",
        "new_revision",
        "new_addendum",
        "new_corrigendum",
      ])
      .gte("observed", since)
      .limit(500),
    cookies(),
  ]);
  if (caseRow.error) throw Error("Sagen kunne ikke hentes");
  const c = caseRow.data;
  if (!c) notFound();
  const isStart = jar.get(START_CASE)?.value === id;
  return (
    <>
      <CaseHeader
        id={id}
        c={c}
        meeting={nextMeeting(next.data?.[0] ?? null)}
        documentCount={documents.count ?? 0}
        newCount={new Set((fresh.data ?? []).map((r) => r.subject_key)).size}
        isStart={isStart}
      />
      <nav className="tabs" aria-label="Sagens faner">
        {Object.entries(tabs).map(([k, label]) => (
          <Link
            key={k}
            href={caseUrl(id, k)}
            aria-current={tab === k ? "page" : undefined}
            className={
              "inline-flex items-center gap-1.5" +
              (k === "datakilder" ? " ms-auto text-xs" : "")
            }
          >
            {label}
            <LinkPending className="ml-0" />
          </Link>
        ))}
      </nav>
      {tab === "moeder" ? (
        <Meetings caseId={id} params={p} />
      ) : tab === "datakilder" ? (
        <Coverage caseId={id} />
      ) : (
        <Documents
          caseId={id}
          unlinked={p.udenMoede === "1"}
          initialDocument={p.dokument}
        />
      )}
    </>
  );
}

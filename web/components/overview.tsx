import Link from "next/link";
import {
  CalendarDays,
  ChevronRight,
  FileText,
  FolderOpen,
  Hourglass,
  Lock,
  Plus,
  Sparkles,
} from "lucide-react";
import { getClient } from "@/lib/server";
import { myCases } from "@/lib/data";
import {
  caseName,
  caseUrl,
  date,
  recentSince,
  rows,
  status,
} from "@/lib/format";
import { docDate, translateSubject } from "@/lib/document-labels";
import { documentType, shortTitle, toneClass } from "@/lib/present";
import { openRequest } from "@/lib/requests";
import { bodyKind } from "@/components/meetings";
import { nextMeeting } from "@/lib/meeting-blocks";
import { Button } from "@/components/ui/button";

export function StatusBadge({ details }: { details: unknown }) {
  const label = status(details);
  const tone =
    label === "Vedtaget"
      ? toneClass.green
      : label === "Under behandling"
        ? toneClass.blue
        : toneClass.slate;
  return (
    <span
      className={
        "rounded-full border px-2 py-0.5 text-[11px] font-semibold " + tone
      }
    >
      {label}
    </span>
  );
}

const NEW_EVENTS = [
  "new_document",
  "new_version",
  "new_revision",
  "new_addendum",
  "new_corrigendum",
];

type CaseRow = Awaited<ReturnType<typeof myCases>>[number];
type DocRow = {
  base_id: string | null;
  version_id: string | null;
  title: string | null;
  subject_label: string | null;
  series: string | null;
  document_date: string | null;
  access: string | null;
};
type NextMeeting = {
  meeting_date: string | null;
  body: string | null;
  title: string | null;
  event_id: string | null;
} | null;

export function CaseCard({
  c,
  latest,
  meeting,
  fresh,
}: {
  c: CaseRow;
  latest: DocRow[];
  meeting: NextMeeting;
  fresh: number;
}) {
  const id = c.case_id!;
  const kind = meeting
    ? bodyKind(meeting.body ?? meeting.title ?? "", Boolean(meeting.event_id))
    : null;
  return (
    <article className="panel flex flex-col" data-testid="case-card">
      <Link
        href={caseUrl(id)}
        className="group flex items-start gap-3 border-b px-5 py-4 hover:bg-accent/40"
      >
        <FolderOpen
          className="size-9 shrink-0 rounded-md bg-secondary p-2 text-primary"
          aria-hidden="true"
        />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <strong className="text-base group-hover:underline">
              {caseName(id, c.short_title || c.title)}
            </strong>
            <StatusBadge details={c.details} />
          </span>
          <span className="block font-mono text-xs text-muted-foreground">
            {id}
          </span>
        </span>
        <ChevronRight
          className="mt-2 size-4 text-muted-foreground"
          aria-hidden="true"
        />
      </Link>
      <div className="grid grid-cols-2 divide-x border-b text-sm">
        <div className="flex items-center gap-2 px-5 py-3">
          <CalendarDays
            className="size-4 shrink-0 text-teal-700"
            aria-hidden="true"
          />
          <span className="min-w-0">
            <span className="block text-xs text-muted-foreground">
              Næste møde
            </span>
            {meeting ? (
              <span
                className="block truncate"
                data-testid="upcoming-meeting"
                title={meeting.body ?? meeting.title ?? ""}
              >
                <strong>{date(meeting.meeting_date)}</strong> · {kind!.label}
              </span>
            ) : (
              <span className="block text-muted-foreground">
                Intet planlagt
              </span>
            )}
          </span>
        </div>
        <div className="flex items-center gap-2 px-5 py-3">
          <Sparkles
            className="size-4 shrink-0 text-emerald-700"
            aria-hidden="true"
          />
          <span>
            <span className="block text-xs text-muted-foreground">
              Nyt (14 dage)
            </span>
            <strong>{fresh}</strong>{" "}
            <span className="text-muted-foreground">
              af {c.document_count ?? 0} dokumenter
            </span>
          </span>
        </div>
      </div>
      <ul className="divide-y">
        {latest.map((d) => {
          const t = documentType(d.series ?? "");
          const title =
            shortTitle(d.title ?? "") ||
            translateSubject(d.subject_label) ||
            (d.title ? "Forslagets tekst" : "Titel ikke oplyst");
          return (
            <li key={d.version_id}>
              <Link
                href={
                  caseUrl(id) + "&dokument=" + encodeURIComponent(d.base_id!)
                }
                className="flex items-center gap-2 px-5 py-2 text-sm hover:bg-accent/40"
              >
                <span
                  className={
                    "w-12 shrink-0 rounded border px-1 py-0.5 text-center font-mono text-[11px] font-semibold " +
                    toneClass[t.tone]
                  }
                  title={t.label}
                >
                  {d.series}
                </span>
                <span className="min-w-0 flex-1 truncate" title={d.title ?? ""}>
                  {title}
                </span>
                {d.access === "public" ? (
                  <FileText
                    className="size-3.5 shrink-0 text-emerald-700"
                    aria-label="Offentlig"
                  />
                ) : (
                  <Lock
                    className="size-3.5 shrink-0 text-slate-400"
                    aria-label="Ikke offentliggjort"
                  />
                )}
                <time className="w-20 shrink-0 text-right text-xs text-muted-foreground">
                  {docDate(d.document_date)}
                </time>
              </Link>
            </li>
          );
        })}
        {!latest.length && <li className="empty">Ingen dokumenter endnu.</li>}
      </ul>
    </article>
  );
}

export async function Overview() {
  const [db, cases] = await Promise.all([getClient(), myCases()]);
  const ids = cases.flatMap((c) => (c.case_id ? [c.case_id] : []));
  const since = recentSince();
  const none = { data: [], error: null };
  const [docs, meetings, changes, requests] = await Promise.all([
    // Per case, so a case with older documents still shows its latest ones.
    Promise.all(
      ids.map((id) =>
        db
          .from("monitor_versions")
          .select(
            "case_id,base_id,version_id,title,subject_label,series,document_date,access",
          )
          .eq("case_id", id)
          .order("document_date", { ascending: false, nullsFirst: false })
          .order("version_id")
          .limit(12)
          .then(rows),
      ),
    ).then((lists) => ({ data: lists.flat(), error: null })),
    ids.length
      ? // The next confirmed meeting date per case, one query per case: a busy case cannot push
        // another case's next meeting out of a shared row limit.
        Promise.all(
          ids.map((id) =>
            db
              .from("monitor_meeting_blocks")
              .select("case_id,meeting_date,bodies,meeting_evidence")
              .eq("case_id", id)
              .eq("confidence", "confirmed")
              .eq("timing", "upcoming_or_today")
              .order("meeting_date")
              .limit(1)
              .then(rows),
          ),
        ).then((lists) => ({ data: lists.flat(), error: null }))
      : none,
    ids.length
      ? db
          .from("monitor_recent_changes")
          .select("case_id,subject_key")
          .in("case_id", ids)
          .in("event_type", NEW_EVENTS)
          .gte("observed", since)
          .limit(2000)
      : none,
    db.from("monitor_my_requests").select("identifier,status"),
  ]);
  const waiting = rows(requests).filter((r) => openRequest(r.status));
  const last = cases
    .map((c) => c.last_success ?? "")
    .sort()
    .at(-1);
  const active = cases.filter((c) => c.active);
  const paused = cases.filter((c) => !c.active);
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Mine lovgivningssager</h1>
          <p className="subtle mt-1 text-sm">Opdateret {date(last, true)}</p>
        </div>
        <Button asChild>
          <Link href="/tilfoej">
            <Plus />
            Tilføj sag
          </Link>
        </Button>
      </div>
      {waiting.length > 0 && (
        <p className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
          <Hourglass className="size-4" aria-hidden="true" />
          {waiting.length === 1
            ? "1 sag afventer første indsamling."
            : waiting.length + " sager afventer første indsamling."}
          <Link className="ms-auto font-medium underline" href="/tilfoej">
            Se status
          </Link>
        </p>
      )}
      {!cases.length && (
        <p className="rounded-lg border border-dashed px-5 py-8 text-center text-sm text-muted-foreground">
          Du følger ingen sager endnu.{" "}
          <Link className="textlink" href="/tilfoej">
            Tilføj din første sag
          </Link>
        </p>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        {active.map((c) => {
          const id = c.case_id!;
          return (
            <CaseCard
              key={id}
              c={c}
              latest={[
                ...new Map(
                  rows(docs)
                    .filter((d) => d.case_id === id)
                    .map((d) => [d.base_id, d]),
                ).values(),
              ].slice(0, 4)}
              meeting={nextMeeting(
                rows(meetings).find((m) => m.case_id === id) ?? null,
              )}
              fresh={
                new Set(
                  rows(changes)
                    .filter((r) => r.case_id === id)
                    .map((r) => r.subject_key),
                ).size
              }
            />
          );
        })}
      </div>
      {paused.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-sm font-semibold text-muted-foreground">
            Sat på pause
          </h2>
          <ul className="flex flex-wrap gap-2">
            {paused.map((c) => (
              <li key={c.case_id}>
                <Link
                  className="tag hover:bg-accent"
                  href={caseUrl(c.case_id!)}
                >
                  {caseName(c.case_id, c.short_title || c.title)}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

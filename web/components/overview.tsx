import { NavLink } from "@/components/nav-link";
import { Clock, Files, Folder, Hourglass, Plus } from "lucide-react";
import { getClient } from "@/lib/server";
import { casePhases, myCases } from "@/lib/data";
import { shared } from "@/lib/corpus";
import {
  caseTitle,
  caseUrl,
  dateTime,
  recentSince,
  rows,
  shortDate,
} from "@/lib/format";
import { translateSubject } from "@/lib/document-labels";
import { isFileLabel, readableTitle, versionNumber } from "@/lib/present";
import { noticeTitle } from "@/lib/body-names";
import { openRequest } from "@/lib/requests";
import {
  baseOf,
  blockHeading,
  bodiesOf,
  nextMeeting,
} from "@/lib/meeting-blocks";
import type { Phase } from "@/lib/phase";
import type { Json } from "@/lib/database.types";
import { Button } from "@/components/ui/button";
import { Mark, PhaseBar, SeriesChip, StatusPill } from "@/components/marks";
import { LinkPending } from "@/components/link-pending";

/** Kept for other views that import the status badge from here. */
export { StatusPill as StatusBadge } from "@/components/marks";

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
  version_label: string | null;
  title: string | null;
  subject_label: string | null;
  series: string | null;
  document_date: string | null;
};
type NextBlock = {
  meeting_date: string | null;
  bodies: Json | null;
  meeting_evidence: boolean | null;
} | null;

/** The readable title of a document; without one, its formatted number. */
function docTitle(d: DocRow, number: string) {
  const raw = d.title ?? "";
  return (
    noticeTitle(raw) ||
    readableTitle(raw) ||
    (raw && !isFileLabel(raw) ? "Forslagets tekst" : "") ||
    translateSubject(d.subject_label) ||
    number
  );
}

export function CaseCard({
  c,
  latest,
  meeting,
  phase,
  fresh,
}: {
  c: CaseRow;
  latest: DocRow[];
  meeting: NextBlock;
  phase: Phase | null;
  fresh: Set<string>;
}) {
  const id = c.case_id!;
  // The user's populærtitel, else the status sheet's title as on the case page.
  const name = c.label || caseTitle(id, c);
  const next = nextMeeting(meeting);
  const heading = meeting ? blockHeading(bodiesOf(meeting.bodies)) : null;
  const where = heading
    ? heading.kind + (heading.forum ? " · " + heading.forum : "")
    : "";
  return (
    <article
      className="@container relative overflow-hidden rounded-[10px] border bg-card transition-colors hover:border-[#c7cac5] dark:hover:border-muted-foreground/50 [&:has(.case-link:focus-visible)]:outline-2 [&:has(.case-link:focus-visible)]:outline-ring"
      data-testid="case-card"
    >
      <div className="grid items-center gap-x-8 gap-y-4 px-6 py-5 @min-[40rem]:grid-cols-[minmax(0,1fr)_minmax(150px,280px)_minmax(140px,200px)]">
        <div className="flex min-w-0 flex-col gap-[5px]">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            {/* The whole card links to the case; the document rows are separate links on top. */}
            <NavLink
              href={caseUrl(id)}
              className="case-link inline-flex items-center gap-1.5 text-[17px] font-semibold outline-none after:absolute after:inset-0 after:content-['']"
            >
              {name}
              <LinkPending className="ml-0" />
            </NavLink>
            <StatusPill details={c.details} />
          </div>
          <span className="font-mono text-xs text-faint">{id}</span>
        </div>
        <div className="min-w-0">{phase && <PhaseBar phase={phase} />}</div>
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-xs text-faint">Næste møde</span>
          {next ? (
            <>
              <span
                className="text-sm font-semibold"
                data-testid="upcoming-meeting"
              >
                {shortDate(next.meeting_date)}
              </span>
              <span className="truncate text-xs text-ink-2" title={where}>
                {where}
              </span>
            </>
          ) : (
            <span className="text-sm text-muted-foreground">
              Intet planlagt
            </span>
          )}
        </div>
      </div>
      <ul
        className="flex flex-col border-t border-line-soft bg-surface-subtle"
        aria-label={"Seneste dokumenter i " + name}
      >
        {latest.map((d) => {
          const number = versionNumber(d.base_id!, d.version_label);
          const title = docTitle(d, number);
          return (
            <li
              key={d.version_id}
              className="border-b border-line-row last:border-b-0"
            >
              <NavLink
                href={
                  caseUrl(id) + "&dokument=" + encodeURIComponent(d.base_id!)
                }
                className="relative z-10 grid grid-cols-[44px_minmax(0,1fr)_auto] items-center gap-3.5 px-6 py-2.5 text-sm hover:bg-surface-hover tab:grid-cols-[44px_minmax(0,1fr)_120px_90px]"
              >
                <SeriesChip series={d.series ?? ""} inLink className="w-11" />
                <span className="min-w-0">
                  <span className="block truncate" title={d.title ?? ""}>
                    {title}
                    {title !== number && (
                      <span className="font-mono text-xs text-faint">
                        {" "}
                        {number}
                      </span>
                    )}
                  </span>
                  <span className="text-[13px] text-ink-2 tab:hidden">
                    {shortDate(d.document_date)}
                  </span>
                </span>
                <span className="hidden text-[13px] text-ink-2 tab:block">
                  {d.document_date ? shortDate(d.document_date) : "—"}
                </span>
                <span>{fresh.has(d.base_id!) && <Mark>Ny</Mark>}</span>
              </NavLink>
            </li>
          );
        })}
        {!latest.length && (
          <li className="px-6 py-3 text-sm text-muted-foreground">
            Ingen dokumenter endnu.
          </li>
        )}
      </ul>
    </article>
  );
}

/** The message after "Luk sag" (lib/actions.ts closeCase). */
function closedMessage(id: string | undefined, kind: string | undefined) {
  if (!id || !/^[0-9]{4}\/[0-9]{4}\([A-Z]{2,5}\)$/.test(id)) return null;
  return kind === "slettes"
    ? `Sagen ${id} er lukket. Indsamlingen er stoppet, og sagens data slettes ved næste daglige kørsel.`
    : `Sagen ${id} er fjernet fra dit overblik. Andre følger den stadig, så den indsamles fortsat og slettes ikke.`;
}

export async function Overview({
  searchParams,
}: {
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = searchParams ? await searchParams : {};
  const one = (v: string | string[] | undefined) =>
    Array.isArray(v) ? v[0] : v;
  const closed = closedMessage(one(params.lukket), one(params.s));
  const [db, cases] = await Promise.all([getClient(), myCases()]);
  const active = cases.filter((c) => c.active);
  const paused = cases.filter((c) => !c.active);
  const ids = active.flatMap((c) => (c.case_id ? [c.case_id] : []));
  const [docs, changes, requests, phases] = await Promise.all([
    // Per case, so a case with older documents still shows its latest ones.
    ids.length
      ? shared("latest-documents", ids.join(), async (corpus) =>
          (
            await Promise.all(
              ids.map((id) =>
                corpus
                  .from("monitor_versions")
                  .select(
                    "case_id,base_id,version_id,version_label,title,subject_label,series,document_date",
                  )
                  .eq("case_id", id)
                  .order("document_date", { ascending: false, nullsFirst: false })
                  .order("version_id")
                  .limit(12)
                  .then(rows),
              ),
            )
          ).flat(),
        )
      : [],
    ids.length
      ? shared("recent-changes", ids.join(), async (corpus) =>
          rows(
            await corpus
              .from("monitor_recent_changes")
              .select("case_id,subject_key")
              .in("case_id", ids)
              .in("event_type", NEW_EVENTS)
              .gte("observed", recentSince())
              .limit(2000),
          ),
        )
      : [],
    db.from("monitor_my_requests").select("identifier,status"),
    casePhases(active),
  ]);
  const waiting = rows(requests).filter((r) => openRequest(r.status));
  const last = cases
    .map((c) => c.last_success ?? "")
    .sort()
    .at(-1);
  // "Ny" is the app's existing rule: a document or one of its versions first seen in the last 14 days.
  const freshOf = (id: string) =>
    new Set(
      changes
        .filter((r) => r.case_id === id && r.subject_key)
        .map((r) => baseOf(r.subject_key!)),
    );
  const fresh = new Map(active.map((c) => [c.case_id!, freshOf(c.case_id!)]));
  const newTotal = [...fresh.values()].reduce((n, s) => n + s.size, 0);
  return (
    <>
      <header className="panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-[clamp(24px,2.4vw,30px)] leading-[1.2]">Mine lovgivningssager</h1>
          <Button asChild className="h-auto bg-brand-mark px-4 py-[9px] text-white hover:bg-brand-mark/90">
            <NavLink href="/tilfoej"><Plus />Tilføj sag</NavLink>
          </Button>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t pt-3 text-xs text-muted-foreground [&_svg]:size-3.5">
          <span className="inline-flex items-center gap-1.5"><Folder aria-hidden />{active.length === 1 ? "1 sag" : active.length + " sager"}</span>
          <span className="inline-flex items-center gap-1.5"><Files aria-hidden />{newTotal === 1 ? "1 nyt dokument" : newTotal + " nye dokumenter"}</span>
          <span className="inline-flex items-center gap-1.5"><Clock aria-hidden />Opdateret {dateTime(last)}</span>
        </div>
      </header>
      {closed && (
        <p
          role="status"
          className="rounded-lg border bg-surface-subtle px-4 py-2.5 text-sm"
        >
          {closed}
        </p>
      )}
      {waiting.length > 0 && (
        <p className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-warning-ink dark:border-amber-900 dark:bg-amber-950">
          <Hourglass className="size-4" aria-hidden="true" />
          {waiting.length === 1
            ? "1 sag afventer første indsamling."
            : waiting.length + " sager afventer første indsamling."}
          <NavLink className="ms-auto font-medium underline" href="/tilfoej">
            Se status
          </NavLink>
        </p>
      )}
      {!cases.length && (
        <p className="rounded-xl border border-dashed px-5 py-8 text-center text-sm text-muted-foreground">
          Du følger ingen sager endnu.{" "}
          <NavLink className="textlink" href="/tilfoej">
            Tilføj din første sag
          </NavLink>
        </p>
      )}
      <div className="flex flex-col gap-4">
        {active.map((c) => {
          const id = c.case_id!;
          return (
            <CaseCard
              key={id}
              c={c}
              latest={docs
                .filter((d) => d.case_id === id)
                // One row per base document: its newest version (the rows are newest first).
                .filter(
                  (d, i, list) =>
                    list.findIndex((x) => x.base_id === d.base_id) === i,
                )
                .slice(0, 3)}
              meeting={phases.get(id)?.next ?? null}
              phase={phases.get(id)?.phase ?? null}
              fresh={fresh.get(id) ?? new Set()}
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
                <NavLink
                  className="tag hover:bg-accent"
                  href={caseUrl(c.case_id!)}
                >
                  {c.label || caseTitle(c.case_id, c)}
                </NavLink>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

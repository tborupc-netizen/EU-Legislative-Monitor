import Link from "next/link";
import {
  ExternalLink,
  FileText,
  Landmark,
  Users,
  UsersRound,
  Workflow,
} from "lucide-react";
import { getClient } from "@/lib/server";
import { caseUrl } from "@/lib/format";
import { shortTitle, toneClass, type Tone } from "@/lib/present";
import { sourceLink } from "@/lib/document-labels";

const levels: Record<string, string> = {
  confirmed: "Bekræftet",
  probable: "Sandsynlig",
  possible: "Mulig",
};

/** The kind of Council body, from its name. Every badge also has a text label. */
export function bodyKind(name: string, procedureEvent = false) {
  const n = name.toLowerCase();
  if (/coreper|permanent representatives|faste repræsentanter/.test(n))
    return { label: "Coreper", tone: "teal" as Tone, icon: UsersRound };
  if (/working party|\bwp\b|attach|arbejdsgruppe/.test(n))
    return { label: "Arbejdsgruppe", tone: "amber" as Tone, icon: Users };
  if (/council|rådet|rådsmøde/.test(n))
    return { label: "Ministerråd", tone: "violet" as Tone, icon: Landmark };
  if (procedureEvent)
    return {
      label: "Procedurehændelse",
      tone: "slate" as Tone,
      icon: Workflow,
    };
  return { label: "Møde", tone: "slate" as Tone, icon: Users };
}

function strings(value: unknown, key: string): string[] {
  if (!value || typeof value !== "object" || !(key in value)) return [];
  const field = (value as Record<string, unknown>)[key];
  return Array.isArray(field)
    ? field.filter((s): s is string => typeof s === "string")
    : [];
}

function DateBlock({
  value,
  upcoming,
}: {
  value: string | null;
  upcoming: boolean;
}) {
  if (!value)
    return (
      <span className="grid size-14 shrink-0 place-items-center rounded-lg border border-dashed text-center text-[11px] text-muted-foreground">
        Uden dato
      </span>
    );
  const d = new Date(value + "T12:00:00Z");
  const part = (o: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("da-DK", { ...o, timeZone: "UTC" }).format(d);
  return (
    <time
      dateTime={value}
      className={
        "grid h-fit w-14 shrink-0 justify-items-center rounded-lg border py-1 leading-tight " +
        (upcoming
          ? "border-teal-300 bg-teal-50 text-teal-900"
          : "border-slate-200 bg-slate-50 text-slate-700")
      }
    >
      <span className="text-[10px] font-semibold uppercase">
        {part({ month: "short" }).replace(".", "")}
      </span>
      <span className="text-lg font-bold">{part({ day: "numeric" })}</span>
      <span className="text-[10px]">{part({ year: "numeric" })}</span>
    </time>
  );
}

export type MeetingRow = {
  meeting_id: string | null;
  meeting_date: string | null;
  title: string | null;
  body: string | null;
  details: unknown;
  meeting_number: string | null;
  event_id: string | null;
  source_url: string | null;
  timing: string | null;
  confidence: string | null;
};
type MeetingDoc = { base: string; id: string; title: string };

export async function Meetings({
  caseId,
  params,
}: {
  caseId: string;
  params: Record<string, string | undefined>;
}) {
  const db = await getClient();
  const wide = params.alle === "1";
  const [meetings, documents, duplicates] = await Promise.all([
    db
      .from("monitor_meetings")
      .select(
        "meeting_id,meeting_date,title,body,details,meeting_number,event_id,source_url,timing,confidence",
      )
      .eq("case_id", caseId)
      .in(
        "confidence",
        wide ? ["confirmed", "probable", "possible"] : ["confirmed"],
      )
      .order("meeting_date", { ascending: true, nullsFirst: false })
      .order("meeting_id")
      .limit(1000),
    db
      .from("monitor_meeting_documents")
      .select("meeting_id,base_id,version_id,title")
      .eq("case_id", caseId)
      .order("version_id")
      .limit(2000),
    db
      .from("monitor_meeting_duplicates")
      .select("meeting_id,duplicate_id")
      .eq("case_id", caseId),
  ]);
  if (meetings.error || documents.error || duplicates.error)
    throw new Error("Møderne kunne ikke hentes.");
  const docs: Record<string, MeetingDoc[]> = {};
  for (const d of documents.data) {
    if (!d.meeting_id || !d.version_id) continue;
    (docs[d.meeting_id] ??= []).push({
      base: d.base_id ?? "",
      id: d.version_id,
      title: d.title ?? "",
    });
  }
  return (
    <MeetingList
      caseId={caseId}
      meetings={meetings.data}
      docs={docs}
      twins={duplicates.data.flatMap((d) => [
        d.meeting_id ?? "",
        d.duplicate_id ?? "",
      ])}
      wide={wide}
      allPast={params.afholdte === "alle"}
    />
  );
}

export function MeetingList({
  caseId,
  meetings,
  docs,
  twins: twinList,
  wide,
  allPast,
}: {
  caseId: string;
  meetings: MeetingRow[];
  docs: Record<string, MeetingDoc[]>;
  twins: string[];
  wide: boolean;
  allPast: boolean;
}) {
  const twins = new Set(twinList);
  const upcoming = meetings.filter((m) => m.timing === "upcoming_or_today");
  const past = meetings
    .filter((m) => m.timing !== "upcoming_or_today")
    .reverse();
  const shownPast = allPast ? past : past.slice(0, 25);
  const href = (extra: Record<string, string>) =>
    caseUrl(caseId, "moeder") +
    "&" +
    new URLSearchParams({ ...(wide ? { alle: "1" } : {}), ...extra });

  function Row({ m }: { m: MeetingRow }) {
    const name = m.body ?? m.title ?? "Organ uafklaret";
    const kind = bodyKind(name, Boolean(m.event_id) && !m.meeting_number);
    const Icon = kind.icon;
    // One chip per base document; the versions discussed are listed in its tooltip.
    const bases = new Map<
      string,
      { id: string; title: string; versions: string[] }
    >();
    for (const d of docs[m.meeting_id ?? ""] ?? []) {
      const base = d.base || d.id;
      const entry = bases.get(base) ?? { id: base, title: "", versions: [] };
      entry.versions.push(d.id);
      entry.title ||= shortTitle(d.title) || "";
      bases.set(base, entry);
    }
    const list = [...bases.values()];
    const topics = strings(m.details, "agenda");
    const page = sourceLink(m.source_url);
    return (
      <li className="flex gap-3 px-4 py-3" data-testid="meeting">
        <DateBlock
          value={m.meeting_date}
          upcoming={m.timing === "upcoming_or_today"}
        />
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={
                "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-semibold " +
                toneClass[kind.tone]
              }
            >
              <Icon className="size-3" aria-hidden="true" />
              {kind.label}
            </span>
            {m.confidence !== "confirmed" && (
              <span className="tag">
                {levels[m.confidence ?? ""] ?? "Uafklaret"}
              </span>
            )}
            {m.timing === "cancelled" && <span className="tag">Aflyst</span>}
            {twins.has(m.meeting_id ?? "") && (
              <span
                className="tag"
                data-testid="meeting-duplicate"
                title="Samme møde kan være registreret i to kilder. Registreringerne bevares hver for sig."
              >
                Mulig dublet
              </span>
            )}
          </div>
          <p className="flex items-start gap-1.5 text-sm font-semibold">
            <span className="min-w-0 break-words">{name}</span>
            {page && (
              <a
                href={page}
                target="_blank"
                rel="noreferrer"
                aria-label={"Rådets mødeside: " + name}
                className="mt-0.5 text-muted-foreground hover:text-primary"
              >
                <ExternalLink className="size-3.5" />
              </a>
            )}
          </p>
          {topics.length > 0 && (
            <details className="text-xs">
              <summary className="text-muted-foreground">
                Dagsordenspunkter ({topics.length})
              </summary>
              <ul className="mt-1 list-disc space-y-0.5 ps-5">
                {topics.map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ul>
            </details>
          )}
          {list.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {list.map((d) => (
                <li key={d.id}>
                  <Link
                    href={
                      caseUrl(caseId, "dokumenter") +
                      "&dokument=" +
                      encodeURIComponent(d.id)
                    }
                    title={
                      d.versions.join(", ") + (d.title ? " · " + d.title : "")
                    }
                    className="inline-flex max-w-96 items-center gap-1 rounded-md border bg-white px-2 py-0.5 text-xs hover:border-primary"
                  >
                    <FileText className="size-3 shrink-0 text-muted-foreground" />
                    <span className="whitespace-nowrap font-mono">{d.id}</span>
                    {d.versions.length > 1 && (
                      <span className="whitespace-nowrap text-muted-foreground">
                        ({d.versions.length} versioner)
                      </span>
                    )}
                    {d.title && (
                      <span className="truncate text-muted-foreground">
                        {d.title}
                      </span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      </li>
    );
  }

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="text-muted-foreground">
          {wide
            ? "Alle registrerede møder, også med sandsynlig eller mulig behandling"
            : "Møder med bekræftet behandling af sagen"}
        </span>
        <Link
          className="textlink"
          href={wide ? caseUrl(caseId, "moeder") : href({})}
        >
          {wide ? "Vis kun bekræftede" : "Vis også mulige møder"}
        </Link>
      </div>
      <section aria-labelledby="kommende">
        <h2 id="kommende" className="mb-2 text-base">
          Kommende møder
        </h2>
        {upcoming.length ? (
          <ul className="divide-y rounded-lg border bg-white">
            {upcoming.map((m) => (
              <Row key={m.meeting_id} m={m} />
            ))}
          </ul>
        ) : (
          <p className="rounded-lg border border-dashed px-4 py-3 text-sm text-muted-foreground">
            Ingen kommende møder registreret.
          </p>
        )}
      </section>
      <section aria-labelledby="afholdte">
        <h2 id="afholdte" className="mb-2 text-base">
          Afholdte møder
        </h2>
        {shownPast.length ? (
          <ul className="divide-y rounded-lg border bg-white">
            {shownPast.map((m) => (
              <Row key={m.meeting_id} m={m} />
            ))}
          </ul>
        ) : (
          <p className="rounded-lg border border-dashed px-4 py-3 text-sm text-muted-foreground">
            Ingen afholdte møder registreret.
          </p>
        )}
        {!allPast && past.length > shownPast.length && (
          <Link
            className="textlink mt-2 inline-block text-sm"
            href={href({ afholdte: "alle" })}
          >
            Vis alle {past.length} afholdte møder
          </Link>
        )}
      </section>
    </section>
  );
}

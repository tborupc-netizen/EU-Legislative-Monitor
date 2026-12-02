import Link from "next/link";
import {
  ExternalLink,
  FileText,
  Globe,
  Landmark,
  Lock,
  Users,
  UsersRound,
  Workflow,
} from "lucide-react";
import { getClient } from "@/lib/server";
import { caseUrl } from "@/lib/format";
import { pages } from "@/lib/paging";
import { shortTitle, toneClass, type Tone } from "@/lib/present";
import { docDate, sourceLink } from "@/lib/document-labels";
import { sourceName } from "@/components/coverage";
import {
  blockAgenda,
  bodiesOf,
  type BlockBody,
  type Registration,
} from "@/lib/meeting-blocks";

const levels: Record<string, string> = {
  confirmed: "Bekræftet",
  probable: "Sandsynlig",
  possible: "Mulig",
};

/** The kind of Council body, from its name. Every badge also has a text label. */
export function bodyKind(name: string, procedureEvent = false) {
  const n = name.toLowerCase();
  if (/coreper|permanent representatives|faste repræsentanter|ständigen vertreter/.test(n))
    return { label: "Coreper", tone: "teal" as Tone, icon: UsersRound };
  if (/working party|\bwp\b|attach|arbejdsgruppe|gruppe/.test(n))
    return { label: "Arbejdsgruppe", tone: "amber" as Tone, icon: Users };
  if (/council|rådet|rådsmøde|\brat\b/.test(n))
    return { label: "Ministerråd", tone: "violet" as Tone, icon: Landmark };
  if (procedureEvent)
    return {
      label: "Procedurehændelse",
      tone: "slate" as Tone,
      icon: Workflow,
    };
  return { label: "Møde", tone: "slate" as Tone, icon: Users };
}

function DateBlock({
  value,
  end,
  upcoming,
}: {
  value: string | null;
  end: string | null;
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
  const last = end && end > value ? new Date(end + "T12:00:00Z") : null;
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
      <span className="text-lg font-bold">
        {part({ day: "numeric" })}
        {last && (
          <span className="text-xs" title={"Til " + docDate(end)}>
            –{last.getUTCDate()}
          </span>
        )}
      </span>
      <span className="text-[10px]">{part({ year: "numeric" })}</span>
    </time>
  );
}

export type MeetingBlock = {
  block_id: string;
  meeting_date: string | null;
  end_date: string | null;
  confidence: string | null;
  timing: string | null;
  meeting_evidence: boolean;
  has_cancelled: boolean;
  bodies: BlockBody[];
};
export type BlockDocument = {
  base: string;
  title: string;
  versions: { id: string; label: string; access: string; confidence: string }[];
};

export async function Meetings({
  caseId,
  params,
}: {
  caseId: string;
  params: Record<string, string | undefined>;
}) {
  const db = await getClient();
  const wide = params.alle === "1";
  // Every block and every document relation of the case, in pages: no fixed limit can hide rows.
  const [blocks, documents] = await Promise.all([
    pages((a, b) => {
      const q = db
        .from("monitor_meeting_blocks")
        .select(
          "block_id,meeting_date,end_date,confidence,timing,meeting_evidence,has_cancelled,bodies",
        )
        .eq("case_id", caseId);
      return (wide ? q : q.eq("confidence", "confirmed"))
        .order("meeting_date", { ascending: true, nullsFirst: false })
        .order("block_id")
        .range(a, b);
    }),
    pages((a, b) =>
      db
        .from("monitor_meeting_block_documents")
        .select(
          "block_id,base_id,version_id,version_label,title,access,document_confidence",
        )
        .eq("case_id", caseId)
        .order("block_id")
        .order("version_id")
        .range(a, b),
    ),
  ]);
  const docs: Record<string, BlockDocument[]> = {};
  const index = new Map<string, BlockDocument>();
  for (const d of documents) {
    if (!d.block_id || !d.version_id) continue;
    const base = d.base_id ?? d.version_id;
    const key = d.block_id + "|" + base;
    let entry = index.get(key);
    if (!entry) {
      entry = { base, title: "", versions: [] };
      index.set(key, entry);
      (docs[d.block_id] ??= []).push(entry);
    }
    entry.title ||= shortTitle(d.title ?? "") || "";
    entry.versions.push({
      id: d.version_id,
      label: d.version_label ?? d.version_id,
      access: String(d.access ?? "unknown"),
      confidence: String(d.document_confidence ?? "possible"),
    });
  }
  return (
    <MeetingList
      caseId={caseId}
      blocks={blocks.flatMap((b) =>
        b.block_id
          ? [
              {
                block_id: b.block_id,
                meeting_date: b.meeting_date,
                end_date: b.end_date,
                confidence: b.confidence,
                timing: b.timing,
                meeting_evidence: b.meeting_evidence === true,
                has_cancelled: b.has_cancelled === true,
                bodies: bodiesOf(b.bodies),
              },
            ]
          : [],
      )}
      docs={docs}
      wide={wide}
      allPast={params.afholdte === "alle"}
    />
  );
}

function statusOf(body: BlockBody) {
  if (body.cancelled) return "Aflyst";
  const moved = body.registrations.flatMap((r) => r.moved_from);
  if (moved.length)
    return "Flyttet fra " + [...new Set(moved)].map((d) => docDate(d)).join(", ");
  return null;
}

function Registrations({ items }: { items: Registration[] }) {
  return (
    <ul className="space-y-1">
      {items.map((r) => {
        const page = sourceLink(r.source_url);
        return (
          <li key={r.meeting_id} className="break-words">
            <span className="font-medium">{r.body ?? r.title ?? r.meeting_id}</span>
            {" · "}
            {r.kind === "procedure_event"
              ? "Procedurehændelse uden mødeside"
              : r.meeting_number
                ? "Møde nr. " + r.meeting_number
                : "Mødeoplysning"}
            {" · "}
            {levels[r.confidence] ?? "Uafklaret"}
            {r.status === "cancelled" && " · Aflyst"}
            {r.moved_from.length > 0 &&
              " · Flyttet fra " + r.moved_from.map((d) => docDate(d)).join(", ")}
            {" · "}
            <span className="text-muted-foreground">
              {r.sources.map(sourceName).join(", ") || "Kilde ikke registreret"}
            </span>
            {page && (
              <a
                href={page}
                target="_blank"
                rel="noreferrer"
                className="ms-1 inline-flex items-center gap-0.5 text-primary hover:underline"
              >
                Officiel side <ExternalLink className="size-3" aria-hidden="true" />
              </a>
            )}
            <span className="ms-1 font-mono text-[10px] text-muted-foreground">
              {r.meeting_id}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function MeetingList({
  caseId,
  blocks,
  docs,
  wide,
  allPast,
}: {
  caseId: string;
  blocks: MeetingBlock[];
  docs: Record<string, BlockDocument[]>;
  wide: boolean;
  allPast: boolean;
}) {
  const upcoming = blocks.filter((m) => m.timing === "upcoming_or_today");
  const past = blocks.filter((m) => m.timing !== "upcoming_or_today").reverse();
  const shownPast = allPast ? past : past.slice(0, 25);
  const href = (extra: Record<string, string>) =>
    caseUrl(caseId, "moeder") +
    "&" +
    new URLSearchParams({ ...(wide ? { alle: "1" } : {}), ...extra });

  function Row({ m }: { m: MeetingBlock }) {
    const topics = blockAgenda(m.bodies);
    const list = docs[m.block_id] ?? [];
    const registrations = m.bodies.flatMap((b) => b.registrations);
    const sources = [...new Set(registrations.flatMap((r) => r.sources))];
    return (
      <li className="flex gap-3 px-4 py-3" data-testid="meeting" data-block={m.block_id}>
        <DateBlock
          value={m.meeting_date}
          end={m.end_date}
          upcoming={m.timing === "upcoming_or_today"}
        />
        <div className="min-w-0 flex-1 space-y-1.5">
          <ul className="space-y-1" aria-label="Organer">
            {m.bodies.map((body) => {
              const name = body.name ?? "Organ uafklaret";
              const kind = bodyKind(name, !body.meeting_evidence);
              const Icon = kind.icon;
              const page = body.registrations
                .map((r) => sourceLink(r.source_url))
                .find(Boolean);
              const status = statusOf(body);
              return (
                <li
                  key={body.key}
                  className="flex flex-wrap items-center gap-1.5"
                  data-testid="meeting-body"
                >
                  <span
                    className={
                      "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-semibold " +
                      toneClass[kind.tone]
                    }
                  >
                    <Icon className="size-3" aria-hidden="true" />
                    {kind.label}
                  </span>
                  <span className="min-w-0 break-words text-sm font-semibold">{name}</span>
                  {page && (
                    <a
                      href={page}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={"Rådets mødeside: " + name}
                      className="text-muted-foreground hover:text-primary"
                    >
                      <ExternalLink className="size-3.5" />
                    </a>
                  )}
                  {body.confidence !== "confirmed" && (
                    <span className="tag">{levels[body.confidence] ?? "Uafklaret"}</span>
                  )}
                  {!body.meeting_evidence && (
                    <span
                      className="tag"
                      title="Registreret som procedurehændelse i EU Law Tracker eller CELLAR. Der er ingen mødeside, mødenummer eller dagsorden for selve mødet."
                    >
                      Procedurehændelse
                    </span>
                  )}
                  {status && <span className="tag">{status}</span>}
                </li>
              );
            })}
          </ul>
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
            <ul className="flex flex-wrap gap-1.5" aria-label="Dokumenter">
              {list.map((d) => {
                const open = d.versions.some((v) => v.access === "public");
                const weak = d.versions.every((v) => v.confidence !== "confirmed");
                return (
                  <li key={d.base}>
                    <Link
                      href={
                        caseUrl(caseId, "dokumenter") +
                        "&dokument=" +
                        encodeURIComponent(d.base)
                      }
                      title={
                        d.versions.map((v) => v.id).join(", ") +
                        (d.title ? " · " + d.title : "")
                      }
                      data-testid="meeting-document"
                      data-base={d.base}
                      className="inline-flex max-w-96 items-center gap-1 rounded-md border bg-white px-2 py-0.5 text-xs hover:border-primary"
                    >
                      <FileText className="size-3 shrink-0 text-muted-foreground" />
                      <span className="whitespace-nowrap font-mono">{d.base}</span>
                      <span className="whitespace-nowrap text-muted-foreground">
                        {d.versions.length > 1
                          ? `(${d.versions.length} versioner)`
                          : d.versions[0]?.label}
                      </span>
                      {open ? (
                        <Globe className="size-3 shrink-0 text-emerald-700" aria-label="Offentlig" />
                      ) : (
                        <Lock className="size-3 shrink-0 text-muted-foreground" aria-label="Ikke verificeret offentlig" />
                      )}
                      {weak && <span className="text-muted-foreground">(mulig)</span>}
                      {d.title && (
                        <span className="truncate text-muted-foreground">{d.title}</span>
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
          <details className="text-xs">
            <summary className="text-muted-foreground">
              Kilder: {sources.map(sourceName).join(", ") || "ikke registreret"} (
              {registrations.length}{" "}
              {registrations.length === 1 ? "registrering" : "registreringer"})
            </summary>
            <div className="mt-1 space-y-1">
              {m.bodies.length > 1 && (
                <p className="text-muted-foreground">
                  Flere organer har behandlet sagen samme dag. De vises samlet, men er
                  registreret hver for sig.
                </p>
              )}
              <Registrations items={registrations} />
            </div>
          </details>
        </div>
      </li>
    );
  }

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="text-muted-foreground">
          {wide
            ? "Alle registrerede mødedatoer, også med sandsynlig eller mulig behandling"
            : "Mødedatoer med bekræftet behandling af sagen"}
          {" · én række pr. dato"}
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
              <Row key={m.block_id} m={m} />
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
              <Row key={m.block_id} m={m} />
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

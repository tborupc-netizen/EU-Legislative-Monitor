import { NavLink } from "@/components/nav-link";
import { ExternalLink, FileText, Globe, Lock } from "lucide-react";
import { bodyLabel } from "@/lib/phase";
import { englishBodyName, noticeTitle } from "@/lib/body-names";
import { Mark, SpineDate, SpineDot, spineRow } from "@/components/marks";
import { caseUrl } from "@/lib/format";
import { byIds, pages } from "@/lib/paging";
import { caseBlocks } from "@/lib/data";
import { shared, type Db } from "@/lib/corpus";
import { readableTitle } from "@/lib/present";
import { docDate, sourceLink } from "@/lib/document-labels";
import { sourceName } from "@/components/coverage";
import {
  blockAgenda,
  bodiesOf,
  knownBodyNames,
  isGenericBody,
  type BlockBody,
  type Registration,
} from "@/lib/meeting-blocks";

const levels: Record<string, string> = {
  confirmed: "Bekræftet",
  probable: "Sandsynlig",
  possible: "Mulig",
};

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
  today,
}: {
  caseId: string;
  params: Record<string, string | undefined>;
  today: string;
}) {
  const wide = params.alle === "1";
  const allPast = params.afholdte === "alle";
  const allBlocks = await caseBlocks(caseId);
  const blocks = wide ? allBlocks : allBlocks.filter((m) => m.confidence === "confirmed");
  const upcoming = blocks.filter((m) => m.timing === "upcoming_or_today");
  const past = blocks.filter((m) => m.timing !== "upcoming_or_today");
  const visible = allPast ? blocks : [...upcoming, ...past.slice(-25)];
  const keys = visible.flatMap((m) => (m.block_id ? [m.block_id] : []));
  const readDocuments = (db: Db, ids?: string[]) => pages((a, b) => {
    const query = db.from("monitor_meeting_block_documents")
      .select("block_id,base_id,version_id,version_label,title,access,document_confidence")
      .eq("case_id", caseId);
    return (ids ? query.in("block_id", ids) : query)
      .order("block_id")
      .order("version_id")
      .range(a, b);
  });
  // In the usual view read only the dates rendered on this page. For large selections one
  // paginated read is cheaper than many repeated evaluations of the consolidated relation view.
  const some = keys.length <= 60 && keys.length < allBlocks.length;
  const documents = keys.length === 0 ? []
    : await shared("meeting-documents", caseId + "|" + (some ? keys.join() : "all"), (db) =>
        some ? byIds(keys, (ids) => readDocuments(db, ids)) : readDocuments(db));
  const visibleIds = new Set(keys);
  const known = knownBodyNames(blocks.map((b) => b.bodies));
  const docs: Record<string, BlockDocument[]> = {};
  const index = new Map<string, BlockDocument>();
  for (const d of documents) {
    if (!d.block_id || !d.version_id || !visibleIds.has(d.block_id)) continue;
    const base = d.base_id ?? d.version_id;
    const key = d.block_id + "|" + base;
    let entry = index.get(key);
    if (!entry) {
      entry = { base, title: "", versions: [] };
      index.set(key, entry);
      (docs[d.block_id] ??= []).push(entry);
    }
    entry.title ||=
      noticeTitle(d.title ?? "") || readableTitle(d.title ?? "") || "";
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
                bodies: bodiesOf(b.bodies, known),
              },
            ]
          : [],
      )}
      docs={docs}
      wide={wide}
      allPast={allPast}
      today={today}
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
            <span
              className="font-medium"
              title={
                r.body && englishBodyName(r.body) !== r.body
                  ? "I kilden: " + r.body
                  : undefined
              }
            >
              {r.body ? englishBodyName(r.body) : (r.title ?? r.meeting_id)}
            </span>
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
  today,
}: {
  caseId: string;
  blocks: MeetingBlock[];
  docs: Record<string, BlockDocument[]>;
  wide: boolean;
  allPast: boolean;
  today: string;
}) {
  const upcoming = blocks.filter((m) => m.timing === "upcoming_or_today");
  const past = blocks.filter((m) => m.timing !== "upcoming_or_today").reverse();
  const shownPast = allPast ? past : past.slice(0, 25);
  const href = (extra: Record<string, string>) =>
    caseUrl(caseId, "moeder") +
    "&" +
    new URLSearchParams({ ...(wide ? { alle: "1" } : {}), ...extra });

  /** One date on the timeline: its bodies, agenda, number of documents and sources. */
  function Row({ m }: { m: MeetingBlock }) {
    const topics = blockAgenda(m.bodies);
    const list = docs[m.block_id] ?? [];
    const registrations = m.bodies.flatMap((b) => b.registrations);
    const sources = [...new Set(registrations.flatMap((r) => r.sources))];
    const upcoming = m.timing === "upcoming_or_today";
    return (
      <li className={spineRow} data-testid="meeting" data-block={m.block_id}>
        <SpineDate
          today={today}
          date={m.meeting_date}
          end={m.end_date}
          upcoming={upcoming}
          empty="?"
        />
        <SpineDot kind={upcoming ? "upcoming" : "held"} />
        <div className="flex min-w-0 flex-col gap-2 pb-7">
          <ul className="flex flex-col gap-1" aria-label="Organer">
            {m.bodies.map((body, i) => {
              const name = body.name ?? "Organ uafklaret";
              const kind = bodyLabel(body.key, name, body.meeting_evidence);
              const page = body.registrations
                .map((r) => sourceLink(r.source_url))
                .find(Boolean);
              const status = statusOf(body);
              return (
                <li
                  key={body.key}
                  className="flex flex-wrap items-center gap-x-2 gap-y-1"
                  data-testid="meeting-body"
                >
                  <h3 className="text-[15px] font-semibold">{kind}</h3>
                  {name !== kind && !isGenericBody(name) && (
                    <span className="min-w-0 text-[13px] break-words text-ink-2">
                      {name}
                    </span>
                  )}
                  {page && (
                    <a
                      href={page}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={"Rådets mødeside: " + name}
                      className="text-faint hover:text-brand"
                    >
                      <ExternalLink className="size-3.5" />
                    </a>
                  )}
                  {i === 0 && m.meeting_date && m.meeting_date > today && (
                    <Mark>Kommende</Mark>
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
            <details className="text-[13px]">
              <summary className="text-faint">
                Dagsordenspunkter ({topics.length})
              </summary>
              <ul className="mt-1 list-disc space-y-0.5 ps-5">
                {topics.map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ul>
            </details>
          )}
          {list.length > 0 ? (
            <details className="text-[13px]">
              <summary className="text-ink-2">
                {list.length === 1 ? "1 dokument" : list.length + " dokumenter"}
              </summary>
              <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Dokumenter">
                {list.map((d) => {
                  const open = d.versions.some((v) => v.access === "public");
                  const weak = d.versions.every((v) => v.confidence !== "confirmed");
                  return (
                    <li key={d.base}>
                      <NavLink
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
                        className="inline-flex max-w-96 items-center gap-1 rounded-md border bg-card px-2 py-0.5 text-xs hover:border-brand"
                      >
                        <FileText className="size-3 shrink-0 text-faint" />
                        <span className="font-mono whitespace-nowrap">{d.base}</span>
                        <span className="whitespace-nowrap text-faint">
                          {d.versions.length > 1
                            ? `(${d.versions.length} versioner)`
                            : d.versions[0]?.label}
                        </span>
                        {open ? (
                          <Globe className="size-3 shrink-0 text-fresh-ink" aria-label="Offentlig" />
                        ) : (
                          <Lock className="size-3 shrink-0 text-faint" aria-label="Ikke verificeret offentlig" />
                        )}
                        {weak && <span className="text-faint">(mulig)</span>}
                        {d.title && (
                          <span className="truncate text-faint">{d.title}</span>
                        )}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </details>
          ) : (
            <span className="text-[13px] text-faint">Ingen dokumenter tilknyttet</span>
          )}
          <details className="text-xs">
            <summary className="text-faint">
              Kilder: {sources.map(sourceName).join(", ") || "ikke registreret"} (
              {registrations.length}{" "}
              {registrations.length === 1 ? "registrering" : "registreringer"})
            </summary>
            <div className="mt-1 space-y-1">
              {m.bodies.length > 1 && (
                <p className="text-faint">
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
    <section className="max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="text-muted-foreground">
          {wide
            ? "Alle registrerede mødedatoer, også med sandsynlig eller mulig behandling"
            : "Mødedatoer med bekræftet behandling af sagen"}
          {" · én række pr. dato"}
        </span>
        <NavLink
          className="textlink"
          href={wide ? caseUrl(caseId, "moeder") : href({})}
        >
          {wide ? "Vis kun bekræftede" : "Vis også mulige møder"}
        </NavLink>
      </div>
      <section aria-labelledby="kommende">
        <h2 id="kommende" className="mb-4 text-base">
          Kommende møder
        </h2>
        {upcoming.length ? (
          <ol className="flex flex-col">
            {upcoming.map((m) => (
              <Row key={m.block_id} m={m} />
            ))}
          </ol>
        ) : (
          <p className="rounded-lg border border-dashed px-4 py-3 text-sm text-muted-foreground">
            Ingen kommende møder registreret.
          </p>
        )}
      </section>
      <section aria-labelledby="afholdte">
        <h2 id="afholdte" className="mb-4 text-base">
          Afholdte møder
        </h2>
        {shownPast.length ? (
          <ol className="flex flex-col">
            {shownPast.map((m) => (
              <Row key={m.block_id} m={m} />
            ))}
          </ol>
        ) : (
          <p className="rounded-lg border border-dashed px-4 py-3 text-sm text-muted-foreground">
            Ingen afholdte møder registreret.
          </p>
        )}
        {!allPast && past.length > shownPast.length && (
          <NavLink
            className="textlink mt-2 inline-block text-sm"
            href={href({ afholdte: "alle" })}
          >
            Vis alle {past.length} afholdte møder
          </NavLink>
        )}
      </section>
    </section>
  );
}

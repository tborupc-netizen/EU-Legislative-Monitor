import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
  CalendarDays,
  ChevronDown,
  ChevronRight,
  FileText,
  Link2,
} from "lucide-react";
import { getClient } from "@/lib/server";
import { observedTime, SourceLink, sourceName } from "@/components/coverage";

const timing: Record<string, string> = {
  upcoming_or_today: "Kommende",
  past: "Afholdte",
  cancelled: "Aflyste",
  undated: "Uden dato",
};
const levels: Record<string, string> = {
  confirmed: "Bekræftet",
  probable: "Sandsynlig",
  possible: "Mulig",
};
const pageSize = 20;

function strings(value: unknown, key: string): string[] {
  if (!value || typeof value !== "object" || !(key in value)) return [];
  const field = (value as Record<string, unknown>)[key];
  return Array.isArray(field)
    ? field.filter((s): s is string => typeof s === "string")
    : [];
}

function meetingDate(value: string | null) {
  return value
    ? new Intl.DateTimeFormat("da-DK", {
        dateStyle: "medium",
        timeZone: "UTC",
      }).format(new Date(value + "T12:00:00Z"))
    : "Dato uafklaret";
}

async function MeetingDetail({
  caseId,
  meetingId,
  details,
  meetingNumber,
  eventId,
  sourceUrl,
  duplicates = [],
}: {
  caseId: string;
  meetingId: string;
  details: unknown;
  meetingNumber: string | null;
  eventId: string | null;
  sourceUrl: string | null;
  duplicates?: { other: string; basis: string }[];
}) {
  const db = await getClient();
  const [versions, relation, recordEvidence] = await Promise.all([
    db
      .from("monitor_meeting_documents")
      .select("base_id,version_id,title,document_confidence")
      .eq("meeting_id", meetingId)
      .eq("case_id", caseId)
      .order("version_id"),
    db
      .from("monitor_relations")
      .select("relation_id,automatic_confidence,decision,confidence")
      .eq("kind", "case_meeting")
      .eq("meeting_id", meetingId)
      .eq("case_id", caseId)
      .eq("accepted", true)
      .maybeSingle(),
    db
      .from("monitor_evidence")
      .select("source,url,basis,observed")
      .eq("kind", "meeting")
      .eq("entity_key", meetingId)
      .order("observed", { ascending: false })
      .limit(10),
  ]);
  if (versions.error || relation.error || recordEvidence.error)
    throw new Error("Mødeoplysningerne kunne ikke hentes.");
  const facts = relation.data?.relation_id
    ? await db
        .from("monitor_evidence")
        .select("source,url,basis,observed")
        .eq("relation_id", relation.data.relation_id)
        .order("observed", { ascending: false })
        .limit(10)
    : { data: [], error: null };
  if (facts.error) throw new Error("Mødets kildebelæg kunne ikke hentes.");
  const agendaIds = strings(details, "agenda_versions");
  const topics = strings(details, "agenda");
  const citations = [...(facts.data ?? []), ...recordEvidence.data];
  const evidence = [
    ...new Map(
      citations.map((e) => [[e.url, e.basis, e.observed].join("|"), e]),
    ).values(),
  ];
  return (
    <div className="space-y-4 border-t bg-muted/25 p-4 text-sm md:px-6">
      <section>
        <h3 className="font-semibold">Sagens behandling</h3>
        <p className="mt-1">
          {meetingNumber
            ? "Officielt mødenummer " + meetingNumber
            : eventId
              ? "Procedurehændelse uden bekræftet fysisk mødenummer"
              : "Møderegistrering uden officielt mødenummer"}{" "}
          · {levels[relation.data?.confidence ?? ""] ?? "Uafklaret"}{" "}
          sagsrelation
        </p>
        {relation.data?.decision === "approved" && <p>Manuelt godkendt</p>}
        {duplicates.length > 0 && (
          <p className="mt-1">
            Muligvis samme fysiske møde som{" "}
            {duplicates
              .map(
                (t) =>
                  t.other +
                  (t.basis === "shared_document"
                    ? " (samme dokumentversion er knyttet til begge)"
                    : " (samme dato og organ i to kildefamilier)"),
              )
              .join(", ")}
            . Registreringerne bevares hver for sig med deres egne kildebelæg.
          </p>
        )}
        <Link
          className="underline underline-offset-4"
          href={"/sag/" + encodeURIComponent(caseId)}
        >
          {caseId}
        </Link>
        {sourceUrl && (
          <div className="mt-1">
            <SourceLink url={sourceUrl} label="Officiel mødeside" />
          </div>
        )}
      </section>
      <section>
        <h3 className="font-semibold">Dagsorden og dokumenter</h3>
        {topics.length > 0 && (
          <ul className="mt-1 list-disc space-y-1 ps-5">
            {topics.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        )}
        {agendaIds.length > 0 && (
          <p className="mt-1">
            Registrerede dagsordener · {agendaIds.join(" · ")}
          </p>
        )}
        {!topics.length && !agendaIds.length && (
          <p className="text-muted-foreground">
            Dagsordenen er uafklaret i de registrerede kilder.
          </p>
        )}
        <ul className="mt-2 divide-y border-y">
          {versions.data.map((doc) => (
            <li className="flex items-start gap-2 py-2" key={doc.version_id}>
              <FileText
                className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                aria-hidden="true"
              />
              <div>
                <Link
                  className="font-medium underline decoration-muted-foreground/40 underline-offset-4"
                  href={
                    "/sag/" +
                    encodeURIComponent(caseId) +
                    "?" +
                    new URLSearchParams({
                      fane: "dokumenter",
                      dokument: doc.base_id ?? "",
                    })
                  }
                >
                  {doc.version_id}
                </Link>
                <span className="ms-2 text-xs text-muted-foreground">
                  {levels[doc.document_confidence ?? ""] ?? "Uafklaret"}{" "}
                  dokumentrelation
                </span>
                {doc.title && (
                  <p className="text-muted-foreground">{doc.title}</p>
                )}
              </div>
            </li>
          ))}
        </ul>
        {!versions.data.length && (
          <p className="mt-1 text-muted-foreground">
            Ingen dokumentversioner knyttet til mødet i denne sag.
          </p>
        )}
      </section>
      <section>
        <h3 className="flex items-center gap-1.5 font-semibold">
          <Link2 className="size-4" aria-hidden="true" />
          Kildebelæg
        </h3>
        <ul className="mt-1 space-y-2">
          {evidence.map((e, i) => (
            <li key={i}>
              <SourceLink url={e.url} label={sourceName(e.source)} />
              <span className="ms-2 text-xs text-muted-foreground">
                {observedTime(e.observed)}
              </span>
              <p className="break-words text-muted-foreground">{e.basis}</p>
            </li>
          ))}
        </ul>
        {!evidence.length && (
          <p className="text-muted-foreground">
            Ingen kildehenvisning registreret.
          </p>
        )}
      </section>
    </div>
  );
}

export async function Meetings({
  caseId,
  params,
}: {
  caseId?: string;
  params: Record<string, string | undefined>;
}) {
  const db = await getClient();
  const level =
    params.relation === "probable" || params.relation === "possible"
      ? params.relation
      : "confirmed";
  const period =
    params.periode && Object.hasOwn(timing, params.periode)
      ? params.periode
      : "";
  const page = Math.max(
    1,
    Math.min(1000000, parseInt(params.side ?? "", 10) || 1),
  );
  let query = db
    .from("monitor_meetings")
    .select(
      "meeting_id,case_id,meeting_date,title,body,details,meeting_number,event_id,source_url,timing,confidence",
      { count: "exact" },
    )
    .eq("confidence", level);
  if (caseId) query = query.eq("case_id", caseId);
  if (period) query = query.eq("timing", period);
  const { data, error, count } = await query
    .order("meeting_date", {
      ascending: period === "upcoming_or_today",
      nullsFirst: false,
    })
    .order("meeting_id")
    .order("case_id")
    .range((page - 1) * pageSize, page * pageSize - 1);
  if (error) throw new Error("Møderne kunne ikke hentes.");
  const ids = [...new Set(data.map((m) => m.meeting_id ?? ""))].filter(Boolean);
  const [left, right] = ids.length
    ? await Promise.all([
        db.from("monitor_meeting_duplicates").select("*").in("meeting_id", ids),
        db
          .from("monitor_meeting_duplicates")
          .select("*")
          .in("duplicate_id", ids),
      ])
    : [
        { data: [], error: null },
        { data: [], error: null },
      ];
  if (left.error || right.error)
    throw new Error("Mødeafstemningen kunne ikke hentes.");
  const twins = new Map<string, { other: string; basis: string }[]>();
  for (const d of [...(left.data ?? []), ...(right.data ?? [])]) {
    for (const [self, other] of [
      [d.meeting_id, d.duplicate_id],
      [d.duplicate_id, d.meeting_id],
    ]) {
      const key = d.case_id + "|" + self;
      if (!twins.has(key)) twins.set(key, []);
      if (!twins.get(key)!.some((t) => t.other === other))
        twins.get(key)!.push({ other: other ?? "", basis: d.basis ?? "" });
    }
  }
  const base = caseId ? "/sag/" + encodeURIComponent(caseId) : "/moeder";
  function url(newPage: number, meeting?: string, owner?: string) {
    const q = new URLSearchParams({ relation: level, side: String(newPage) });
    if (caseId) q.set("fane", "moeder");
    if (period) q.set("periode", period);
    if (meeting && owner) {
      q.set("moede", meeting);
      q.set("moedesag", owner);
    }
    return base + "?" + q.toString();
  }
  const field = "rounded-md border bg-background px-2.5 py-1.5 text-sm";
  return (
    <section className="space-y-4">
      <form
        action={base}
        className="flex flex-wrap items-end gap-3 border-b pb-4"
      >
        {caseId && <input type="hidden" name="fane" value="moeder" />}
        <label className="grid gap-1 text-xs font-medium text-muted-foreground">
          Sagsrelation
          <select className={field} name="relation" defaultValue={level}>
            {Object.entries(levels).map(([k, v]) => (
              <option key={k} value={k}>
                {v} behandling
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-xs font-medium text-muted-foreground">
          Periode
          <select className={field} name="periode" defaultValue={period}>
            <option value="">Alle perioder</option>
            {Object.entries(timing).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" variant="outline" size="sm">
          Anvend filtre
        </Button>
      </form>
      <p className="text-sm text-muted-foreground">
        {count ?? 0} registrerede møderelationer · {levels[level]} behandling
      </p>
      {Object.entries(timing).map(([key, title]) => {
        const group = data.filter((row) => row.timing === key);
        if (!group.length) return null;
        return (
          <section key={key}>
            <h2 className="mb-2 text-base font-semibold">{title}</h2>
            <div className="divide-y overflow-hidden rounded-md border">
              {group.map((row) => {
                const id = row.meeting_id ?? "",
                  owner = row.case_id ?? "";
                const open = params.moede === id && params.moedesag === owner;
                return (
                  <article key={id + "|" + owner}>
                    <Link
                      scroll={false}
                      aria-expanded={open}
                      data-testid="meeting-open"
                      className="flex items-start gap-3 px-3 py-3 hover:bg-muted/60 sm:items-center"
                      href={open ? url(page) : url(page, id, owner)}
                    >
                      <span className="hidden w-28 shrink-0 items-center gap-2 text-sm tabular-nums text-muted-foreground sm:inline-flex">
                        <CalendarDays className="size-4" />
                        {meetingDate(row.meeting_date)}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-xs text-muted-foreground sm:hidden">
                          {meetingDate(row.meeting_date)}
                        </span>
                        <span className="block break-words text-sm font-medium">
                          {row.body ?? row.title ?? "Organ uafklaret"}
                        </span>
                        <span className="block break-words text-xs text-muted-foreground">
                          {row.title && row.title !== row.body
                            ? row.title + " · "
                            : ""}
                          {!caseId && owner + " · "}
                          {row.meeting_number
                            ? "Møde nr. " + row.meeting_number
                            : row.event_id
                              ? "Procedurehændelse"
                              : "Møderegistrering"}
                        </span>
                      </span>
                      {twins.has(owner + "|" + id) && (
                        <span
                          className="tag shrink-0"
                          data-testid="meeting-duplicate"
                          title={twins
                            .get(owner + "|" + id)!
                            .map(
                              (t) =>
                                t.other +
                                ": " +
                                (t.basis === "shared_document"
                                  ? "samme dokumentversion er knyttet til begge registreringer"
                                  : "samme dato og samme organ i to kildefamilier"),
                            )
                            .join("; ")}
                        >
                          Mulig dublet
                        </span>
                      )}
                      {open ? (
                        <ChevronDown className="size-4 shrink-0" />
                      ) : (
                        <ChevronRight className="size-4 shrink-0" />
                      )}
                    </Link>
                    {open && (
                      <MeetingDetail
                        caseId={owner}
                        meetingId={id}
                        details={row.details}
                        meetingNumber={row.meeting_number}
                        eventId={row.event_id}
                        sourceUrl={row.source_url}
                        duplicates={twins.get(owner + "|" + id) ?? []}
                      />
                    )}
                  </article>
                );
              })}
            </div>
          </section>
        );
      })}
      {!data.length && (
        <p className="rounded-md border border-dashed p-5 text-sm">
          Ingen registrerede møder med de valgte filtre.
        </p>
      )}
      {(page > 1 || (count ?? 0) > pageSize) && (
        <nav
          aria-label="Sider med møder"
          className="flex items-center gap-4 text-sm"
        >
          {page > 1 && (
            <Link href={url(page - 1)} className="underline">
              Forrige side
            </Link>
          )}
          <span>
            Side {page} af {Math.max(1, Math.ceil((count ?? 0) / pageSize))}
          </span>
          {page * pageSize < (count ?? 0) && (
            <Link href={url(page + 1)} className="underline">
              Næste side
            </Link>
          )}
        </nav>
      )}
      {caseId && (
        <Link
          href={
            "/sag/" +
            encodeURIComponent(caseId) +
            "?fane=dokumenter&udenMoede=1"
          }
          className="inline-flex items-center gap-2 text-sm underline underline-offset-4"
        >
          <FileText className="size-4" />
          Dokumenter uden mødetilknytning
        </Link>
      )}
      <p className="text-xs text-muted-foreground">
        Historisk dækning varierer mellem organer og kilder. Der kan have været
        behandling ved andre møder.
      </p>
    </section>
  );
}

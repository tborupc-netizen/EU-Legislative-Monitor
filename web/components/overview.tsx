import Link from "next/link";
import {
  ArrowRight,
  FolderOpen,
  FileText,
  CalendarDays,
  Activity,
  Plus,
  Clock3,
} from "lucide-react";
import { getClient } from "@/lib/server";
import {
  caseName,
  caseUrl,
  rows,
  date,
  status,
  disclosures,
} from "@/lib/format";
import type { Database } from "@/lib/database.types";
import { Button } from "@/components/ui/button";
import {
  openRequest,
  requestStatus,
  runStatus,
  structuralLimits,
} from "@/lib/requests";
type Case = Database["public"]["Views"]["monitor_my_cases"]["Row"];
export function CaseList({ cases }: { cases: Case[] }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Mine lovgivningssager</h2>
        <span className="tag">{cases.length}</span>
      </div>
      {cases.map((c) => (
        <Link
          className="lineitem hover:bg-accent/50"
          key={c.case_id}
          href={caseUrl(c.case_id!)}
        >
          <span className="flex min-w-0 items-center gap-3">
            <FolderOpen className="size-8 shrink-0 rounded-md bg-secondary p-2 text-primary" />
            <span>
              <strong>{caseName(c.case_id, c.short_title || c.title)}</strong>
              <small className="block subtle">{c.case_id}</small>
            </span>
          </span>
          <span className="flex items-center gap-3">
            <span className="tag">{status(c.details)}</span>
            <span className="hidden text-sm subtle sm:inline">
              {c.document_count ?? 0} dokumenter
            </span>
            <ArrowRight size={15} />
          </span>
        </Link>
      ))}
      {!cases.length && (
        <p className="empty">
          Du følger ingen sager endnu.{" "}
          <Link className="textlink" href="/tilfoej">
            Tilføj din første sag
          </Link>
        </p>
      )}
    </section>
  );
}
export function ChangesList({
  changes,
}: {
  changes: Database["public"]["Views"]["monitor_recent_changes"]["Row"][];
}) {
  const labels: Record<string, string> = {
    access_changed: "Ændret adgang",
    language_access_changed: "Ændret sprogadgang",
    new_document: "Nyt dokument",
    new_revision: "Ny revision",
    new_addendum: "Nyt tillæg",
    new_corrigendum: "Ny rettelse",
    new_language: "Ny sprogudgave",
    new_meeting: "Nyt møde",
    new_version: "Ny version",
  };
  return (
    <>
      {changes.map((r) => (
        <div className="lineitem" key={r.case_id + ":" + r.source_row}>
          <div>
            <strong>{r.subject_key}</strong>
            <p className="subtle">
              {labels[r.event_type ?? ""] ?? r.event_type} ·{" "}
              {caseName(r.case_id)}{" "}
              {typeof r.old_value === "string" && disclosures[r.old_value]
                ? " · " +
                  disclosures[r.old_value] +
                  " → " +
                  (disclosures[String(r.new_value)] ?? "Uafklaret")
                : ""}
            </p>
          </div>
          <time>{date(r.observed, true)}</time>
        </div>
      ))}
      {!changes.length && (
        <p className="empty">Ingen registrerede ændringer i udvalget.</p>
      )}
    </>
  );
}
export async function Overview() {
  const db = await getClient();
  const cases = rows(
    await db.from("monitor_my_cases").select("*").order("case_id"),
  );
  const active = cases.filter((c) => c.active),
    ids = active.flatMap((c) => (c.case_id ? [c.case_id] : []));
  const [docs, meetings, changes, issues, quality, production, requests] =
    await Promise.all([
      ids.length
        ? db
            .from("monitor_versions")
            .select("case_id,version_id,base_id,title,document_date")
            .in("case_id", ids)
            .order("document_date", { ascending: false, nullsFirst: false })
            .order("version_id")
            .limit(7)
        : { data: [], error: null },
      ids.length
        ? db
            .from("monitor_meetings")
            .select("case_id,meeting_id,title,meeting_date,body,event_id")
            .in("case_id", ids)
            .eq("confidence", "confirmed")
            .eq("timing", "upcoming_or_today")
            .order("meeting_date")
            .limit(5)
        : { data: [], error: null },
      ids.length
        ? db
            .from("monitor_recent_changes")
            .select("*")
            .in("case_id", ids)
            .in("event_type", ["access_changed", "language_access_changed"])
            .order("observed", { ascending: false })
            .limit(5)
        : { data: [], error: null },
      ids.length
        ? db
            .from("monitor_source_coverage")
            .select("*")
            .in("case_id", ids)
            .in("latest_outcome", [
              "failed",
              "partial",
              "blocked",
              "download_error",
              "extract_error",
            ])
            .limit(6)
        : { data: [], error: null },
      db
        .from("monitor_run_quality")
        .select("gaps,complete,observed")
        .order("observed", { ascending: false })
        .limit(1),
      db
        .from("monitor_collection_status")
        .select("*")
        .order("started_at", { ascending: false })
        .limit(1),
      db
        .from("monitor_my_requests")
        .select("identifier,status,case_id")
        .order("created_at", { ascending: false }),
    ]);
  const last = active
      .map((c) => c.last_success ?? "")
      .sort()
      .at(-1),
    run = rows(quality)[0],
    latest = rows(production)[0],
    waiting = rows(requests).filter((r) => openRequest(r.status));
  const caseNames = new Map(
    cases.map((c) => [
      c.case_id,
      caseName(c.case_id, c.short_title || c.title),
    ]),
  );
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Overblik</h1>
          <p className="subtle mt-1">
            Lovgivningsarbejdet i Rådet for dine overvågede sager.
          </p>
        </div>
        <Button asChild>
          <Link href="/tilfoej">
            <Plus />
            Tilføj lovgivningssag
          </Link>
        </Button>
      </div>
      <div className="grid grid-cols-1 divide-y rounded-lg border bg-sidebar/60 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        {[
          [FolderOpen, "Aktive overvågninger", active.length],
          [
            FileText,
            "Dokumenter i fulgte sager",
            active.reduce((n, c) => n + (c.document_count ?? 0), 0),
          ],
          [Clock3, "Seneste vellykkede opdatering", date(last, true)],
        ].map(([Icon, label, v]) => {
          const I = Icon as typeof Clock3;
          return (
            <div className="px-5 py-4" key={String(label)}>
              <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
                <I size={15} />
                {String(label)}
              </div>
              <p className="mt-1.5 text-xl font-semibold">
                {v as string | number}
              </p>
            </div>
          );
        })}
      </div>
      <CaseList cases={cases} />
      <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
        <section className="panel">
          <h2 className="panel-head">Seneste dokumenter</h2>
          {rows(docs).map((d) => (
            <Link
              className="lineitem hover:bg-accent/50"
              key={d.case_id + d.version_id!}
              href={
                caseUrl(d.case_id!, "dokumenter") +
                "&dokument=" +
                encodeURIComponent(d.base_id!)
              }
            >
              <span className="min-w-0 flex-1">
                <strong className="text-primary">{d.version_id}</strong>
                <span className="block truncate subtle">
                  {d.title || "Titel ikke oplyst"}
                </span>
              </span>
              <time className="text-xs subtle">{date(d.document_date)}</time>
            </Link>
          ))}
          {!docs.data?.length && (
            <p className="empty">Ingen dokumenter i de aktive overvågninger.</p>
          )}
        </section>
        <div className="space-y-5">
          <section className="panel">
            <div className="panel-head">
              <h2>Kommende møder</h2>
              <CalendarDays size={17} />
            </div>
            {rows(meetings).map((m) => (
              <Link
                href={caseUrl(m.case_id!, "moeder")}
                className="lineitem hover:bg-accent/50"
                key={m.case_id + m.meeting_id!}
                data-testid="upcoming-meeting"
              >
                <span className="min-w-0">
                  <strong className="block text-sm">
                    {m.body || m.title || "Organ uafklaret"}
                  </strong>
                  <span className="block truncate text-xs subtle">
                    {caseNames.get(m.case_id) ?? caseName(m.case_id)} ·{" "}
                    {m.case_id}
                    {m.event_id ? " · Procedurehændelse" : ""}
                  </span>
                </span>
                <time className="text-xs subtle">{date(m.meeting_date)}</time>
              </Link>
            ))}
            {!meetings.data?.length && (
              <p className="empty">
                Ingen kommende møder med bekræftet sagsbehandling er
                registreret.
              </p>
            )}
          </section>
          <section className="panel">
            <div className="panel-head">
              <h2>Datakvalitet</h2>
              <Activity size={17} />
            </div>
            {rows(issues).map((i) => (
              <Link
                href={caseUrl(i.case_id!, "datakilder")}
                className="lineitem"
                key={i.source + i.case_id!}
              >
                {i.source} · {caseName(i.case_id)}{" "}
                <span className="tag">Kildeproblem</span>
              </Link>
            ))}
            {run?.gaps?.map((g) => (
              <p key={g} className="lineitem">
                {g}
              </p>
            ))}
            {!issues.data?.length && !run?.gaps?.length && (
              <p className="empty">
                {!run
                  ? "Ingen kørselsmåling."
                  : run.complete
                    ? "Ingen registrerede dækningsadvarsler i seneste måling."
                    : "Seneste måling var ufuldstændig."}
              </p>
            )}
          </section>
        </div>
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <section className="panel" aria-labelledby="collection-title">
          <div className="panel-head">
            <h2 id="collection-title">Indsamlingsstatus</h2>
            <span className="tag">
              {latest
                ? (runStatus[latest.status ?? ""] ?? latest.status)
                : "Ingen produktionskørsel"}
            </span>
          </div>
          <div className="space-y-2 px-5 py-4 text-sm">
            {latest ? (
              <p>
                Seneste automatiske indsamling startede{" "}
                {date(latest.started_at, true)}
                {latest.finished_at
                  ? " og sluttede " + date(latest.finished_at, true)
                  : ""}
                . {latest.cases ?? 0} sager, {latest.problems ?? 0} registrerede
                kildeproblemer.
              </p>
            ) : (
              <p className="subtle">
                Den daglige produktionsindsamling har ikke kørt endnu.
              </p>
            )}
            {Array.isArray(latest?.gaps) && latest.gaps.length > 0 && (
              <p className="text-amber-800">
                Mulige dækningshuller: {latest.gaps.map(String).join(" · ")}
              </p>
            )}
            <details className="pt-1">
              <summary className="cursor-pointer font-medium">
                Kendte strukturelle dækningsbegrænsninger
              </summary>
              <ul className="mt-2 list-disc space-y-1 ps-5 subtle">
                {structuralLimits.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
            </details>
          </div>
        </section>
        <section className="panel" aria-labelledby="requests-progress">
          <div className="panel-head">
            <h2 id="requests-progress">Nye sagsanmodninger</h2>
            <span className="tag">{waiting.length}</span>
          </div>
          {waiting.slice(0, 5).map((r) => (
            <Link
              href="/tilfoej"
              className="lineitem hover:bg-accent/50"
              key={r.identifier}
            >
              <span className="font-mono text-sm">{r.identifier}</span>
              <span className="tag">
                {requestStatus[r.status ?? ""] ?? r.status}
              </span>
            </Link>
          ))}
          {!waiting.length && <p className="empty">Ingen åbne anmodninger.</p>}
        </section>
      </div>
      <section className="panel">
        <h2 className="panel-head">Ændringer i offentlighedsstatus</h2>
        <ChangesList changes={rows(changes)} />
      </section>
    </>
  );
}

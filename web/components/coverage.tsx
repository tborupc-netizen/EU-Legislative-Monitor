import { CircleAlert, ExternalLink, Radio } from "lucide-react";
import { getClient } from "@/lib/server";
import { runStatus, structuralLimits } from "@/lib/requests";

const sources: Record<string, string> = {
  cellar: "CELLAR",
  rss: "Rådets RSS",
  tracker: "EU Law Tracker",
  tracker_xml: "EU Law Tracker · XML",
  register: "Rådets dokumentregister",
  meeting: "Rådets mødeside",
  pdf: "Dokumentfiler",
  calendar: "Rådets kalender",
  eurlex: "EUR-Lex",
  reference_pdf: "Kontrolreference",
  parlament_at: "Østrigs parlament, EU-database",
  rss_archive: "Rådets RSS-arkiv",
};

export function sourceName(value: string | null) {
  return value ? (sources[value] ?? value) : "Ukendt kilde";
}

export function observedTime(value: string | null) {
  return value
    ? new Intl.DateTimeFormat("da-DK", {
        timeZone: "Europe/Copenhagen",
        dateStyle: "short",
        timeStyle: "short",
      }).format(new Date(value))
    : "Ikke registreret";
}

export function SourceLink({
  url,
  label,
}: {
  url: string | null;
  label: string;
}) {
  if (!url) return null;
  try {
    const target = new URL(url);
    if (
      target.protocol !== "https:" ||
      !(
        target.hostname === "europa.eu" ||
        target.hostname.endsWith(".europa.eu")
      )
    )
      return null;
  } catch {
    return null;
  }
  return (
    <a
      href={url}
      className="inline-flex items-center gap-1 underline decoration-muted-foreground/50 underline-offset-4"
      rel="noreferrer"
      target="_blank"
    >
      {label}
      <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="sr-only"> (nyt vindue)</span>
    </a>
  );
}

const outcomes: Record<string, string> = {
  parsed: "Behandlet",
  indexed: "Dokumenthoved læst",
  saved_html: "Kontrolopslag gemt",
  received: "Modtaget",
  failed: "Fejl",
  blocked: "Adgang begrænset",
  partial: "Ufuldstændigt svar",
  download_error: "Hentefejl",
  extract_error: "Tekstudtræk fejlede",
  no_text: "Ingen udtrækkelig tekst på første side",
  partial_text: "Dokumenthoved læst",
  not_needed: "Ikke hentet: engelsk dokumenthoved bruges",
  disabled: "Deaktiveret",
  budget: "Forespørgselsbudget brugt",
  unchanged: "Uændret siden sidst",
};

const active = new Set([
  "parsed",
  "indexed",
  "saved_html",
  "received",
  "unchanged",
]);

function sourceStatus(outcome: string | null) {
  if (!outcome) return "Ikke observeret";
  if (outcome === "disabled") return "Deaktiveret";
  if (active.has(outcome)) return "Aktiv";
  return "Fejl ved seneste forsøg";
}

type CoverageRow = {
  case_id: string | null;
  source: string | null;
  latest_outcome: string | null;
  last_success: string | null;
  observed_versions: number | null;
};

function registerState(rows: CoverageRow[]) {
  const own = rows.filter((r) => r.source === "register");
  const specific = own.find(
    (r) => r.case_id && active.has(r.latest_outcome ?? ""),
  );
  const shared = own.find((r) => !r.case_id);
  const row = specific ?? shared ?? own[0];
  if (!row)
    return {
      label: "Ikke konfigureret",
      text: "Ingen kørsel har registreret status for registerintegrationen.",
    };
  if (row.latest_outcome === "disabled")
    return {
      label: "Deaktiveret",
      text: "Registeret er sagens primære kilde, men den automatiske integration er slået fra, indtil Rådets adgangsvilkår er afklaret, og ejeren har godkendt aktiveringen. Dokumenter og offentlighedsstatus kommer indtil da fra de supplerende kilder.",
    };
  if (active.has(row.latest_outcome ?? ""))
    return {
      label:
        row.latest_outcome === "saved_html"
          ? "Daterede kontrolopslag"
          : "Aktiv",
      text: `Seneste vellykkede registeropslag ${observedTime(row.last_success)}.`,
    };
  return {
    label: outcomes[row.latest_outcome ?? ""] ?? "Fejl",
    text: "Seneste registeropslag lykkedes ikke. Indsamlingen stopper ved blokering og forsøger igen ved næste kørsel.",
  };
}

function archiveProgress(q: {
  complete: boolean | null;
  row_count?: number | null;
  total?: number | null;
}) {
  if (q.complete)
    return "Hele det gemte RSS-arkiv er gennemgået for sagen. Nye og ændrede poster behandles ved hver kørsel.";
  const read = q.row_count ?? 0;
  const count = (n: number) => n.toLocaleString("da-DK");
  const progress = q.total
    ? `${count(Math.min(read, q.total))} af ${count(q.total)}`
    : count(read);
  return `${progress} poster i det gemte RSS-arkiv er gennemgået for sagen. Nye poster behandles allerede ved hver kørsel.`;
}

export async function Coverage({ caseId }: { caseId: string }) {
  const db = await getClient();
  const [specific, shared, runs, production, history] = await Promise.all([
    db
      .from("monitor_source_coverage")
      .select("*")
      .eq("case_id", caseId)
      .order("source"),
    db
      .from("monitor_source_coverage")
      .select("*")
      .is("case_id", null)
      .order("source"),
    db
      .from("monitor_run_quality")
      .select("*")
      .order("observed", { ascending: false })
      .limit(10),
    db
      .from("monitor_collection_status")
      .select("*")
      .order("started_at", { ascending: false })
      .limit(5),
    // Phase 6E queue. Before the migration is installed the view is missing: shown as unknown.
    db.from("monitor_history_status").select("*").eq("case_id", caseId),
  ]);
  if (specific.error || shared.error || runs.error || production.error)
    throw new Error("Kildedækningen kunne ikke hentes.");
  const coverage = [...specific.data, ...shared.data];
  const register = registerState(coverage);
  const queue = history.error ? null : history.data;
  return (
    <div className="space-y-7">
      <section aria-labelledby="history-title">
        <h2 id="history-title" className="text-lg font-semibold">
          Historisk indsamling
        </h2>
        {queue === null ? (
          <p
            className="mt-1 text-sm text-muted-foreground"
            data-testid="history-status"
          >
            Status for den historiske indsamling er ikke tilgængelig endnu.
          </p>
        ) : queue.length === 0 ? (
          <p
            className="mt-1 text-sm text-muted-foreground"
            data-testid="history-status"
          >
            Ingen historiske indsamlingsopgaver er registreret for sagen.
          </p>
        ) : (
          <ul className="mt-2 divide-y rounded-md border">
            {queue.map((q) => (
              <li
                key={q.source}
                className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm"
                data-testid="history-status"
              >
                <span className="font-medium">{sourceName(q.source)}</span>
                {q.source === "rss_archive" ? (
                  <>
                    <span className="tag">
                      {q.complete ? "Gennemgået" : "I gang"}
                    </span>
                    <span className="text-muted-foreground">
                      {archiveProgress(q)}
                    </span>
                  </>
                ) : (
                  <>
                    <span className="tag">
                      {q.complete
                        ? "Afsluttet inden for søgegrundlaget"
                        : "I gang"}
                    </span>
                    <span className="text-muted-foreground">
                      {q.complete_tasks ?? 0} af {q.tasks ?? 0} søgninger
                      afsluttet · {q.open_items ?? 0} dokumentsider afventer
                      {q.failed_items
                        ? ` · ${q.failed_items} med fejl, prøves igen`
                        : ""}
                      {q.incomplete_searches
                        ? ` · ${q.incomplete_searches} søgninger med ufuldstændige resultater`
                        : ""}
                    </span>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-sm text-muted-foreground">
          Historiske søgninger fortsætter over flere kørsler. En søgning er
          først afsluttet, når alle resultatsider og tilhørende dokumentsider er
          behandlet. Nye, genåbnede og ændrede sager sammenholdes også med hele
          det gemte RSS-arkiv over flere kørsler.
        </p>
      </section>
      <section aria-labelledby="register-title">
        <h2 id="register-title" className="text-lg font-semibold">
          Rådets dokumentregister
        </h2>
        <p className="mt-1 text-sm" data-testid="register-status">
          <span className="tag me-2">{register.label}</span>
          {register.text}
        </p>
        <p className="mt-2 text-sm text-muted-foreground">
          Fuldstændig dækning er ikke dokumenteret for denne sag. Tallene
          nedenfor viser, hvad hver kilde faktisk har leveret, ikke en
          dækningsgrad.
        </p>
      </section>
      <section aria-labelledby="production-title">
        <h2 id="production-title" className="text-lg font-semibold">
          Automatisk indsamling
        </h2>
        <p className="mt-1 mb-3 text-sm text-muted-foreground">
          Den daglige kørsel starter omkring kl. 06 dansk tid. GitHub Actions
          kan forsinke planlagte kørsler.
        </p>
        <ul className="divide-y rounded-md border">
          {production.data.map((r) => (
            <li
              key={r.production_run_id}
              className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm"
              data-testid="production-run"
            >
              <span>{observedTime(r.started_at)}</span>
              <span className="tag">
                {runStatus[r.status ?? ""] ?? r.status}
              </span>
              <span className="text-muted-foreground">
                {r.cases ?? 0} sager · {r.problems ?? 0} kildeproblemer
              </span>
              {Array.isArray(r.gaps) && r.gaps.length > 0 && (
                <span className="w-full text-warning-ink">
                  Mulige dækningshuller · {r.gaps.map(String).join(" · ")}
                </span>
              )}
            </li>
          ))}
        </ul>
        {!production.data.length && (
          <p className="text-sm text-muted-foreground">
            Ingen automatiske produktionskørsler er registreret endnu.
          </p>
        )}
        <h3 className="mt-4 font-semibold">
          Kendte strukturelle dækningsbegrænsninger
        </h3>
        <ul className="mt-1 list-disc space-y-1 ps-5 text-sm text-muted-foreground">
          {structuralLimits.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="coverage-title">
        <h2 id="coverage-title" className="text-lg font-semibold">
          Kildedækning
        </h2>
        <p className="mt-1 mb-3 text-sm text-muted-foreground">
          Tidspunkter er observationer i dansk tid. Fælles kildetjek gælder hele
          indsamlingen.
        </p>
        {coverage.length ? (
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-left text-sm">
              <thead className="bg-muted/50 text-xs text-muted-foreground">
                <tr>
                  {[
                    "Kilde",
                    "Status",
                    "Seneste forsøg",
                    "Seneste succes",
                    "Dokumenter / versioner",
                    "Seneste udfald",
                    "Seneste problem",
                  ].map((s) => (
                    <th className="px-3 py-2.5 font-medium" key={s}>
                      {s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {coverage.map((r) => (
                  <tr
                    className="border-t"
                    key={String(r.case_id) + "/" + r.source}
                  >
                    <th className="px-3 py-2.5 font-medium">
                      {sourceName(r.source)}
                      {!r.case_id && (
                        <small className="block text-muted-foreground">
                          Fælles kildetjek
                        </small>
                      )}
                    </th>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {sourceStatus(r.latest_outcome)}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {observedTime(r.last_attempt)}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {observedTime(r.last_success)}
                    </td>
                    <td className="px-3 py-2 tabular-nums">
                      {r.case_id
                        ? `${r.observed_bases ?? "–"} / ${r.observed_versions ?? "–"}`
                        : "–"}
                    </td>
                    <td className="px-3 py-2">
                      {r.latest_outcome
                        ? (outcomes[r.latest_outcome] ?? r.latest_outcome)
                        : "Ikke registreret"}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {r.last_problem ? (
                        <span className="inline-flex items-center gap-1.5">
                          <CircleAlert className="size-4 text-warning-ink" />
                          {observedTime(r.last_problem)}
                        </span>
                      ) : (
                        "Ingen registreret"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p>Ingen registrerede kildeobservationer.</p>
        )}
      </section>
      <section aria-labelledby="runs-title">
        <h2 id="runs-title" className="text-lg font-semibold">
          Kørselskvalitet
        </h2>
        <p className="mt-1 mb-3 text-sm text-muted-foreground">
          De seneste kørsler for hele indsamlingen. Uobserverede dokumenter og
          møder kan forekomme.
        </p>
        <ul className="divide-y rounded-md border">
          {runs.data.map((r) => (
            <li
              className="flex flex-wrap items-start gap-3 px-4 py-3 text-sm"
              key={r.run_id}
            >
              <Radio
                className="mt-0.5 size-4 text-muted-foreground"
                aria-hidden="true"
              />
              <span>{observedTime(r.observed)}</span>
              <span className="text-muted-foreground">
                {r.complete === true
                  ? "Måling gennemført"
                  : r.complete === false
                    ? "Ufuldstændig måling"
                    : "Kørsel uden målingsresumé"}
              </span>
              {r.gaps?.length ? (
                <p className="w-full text-warning-ink">
                  Mulige dækningshuller · {r.gaps.join(" · ")}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
        {!runs.data.length && (
          <p className="mt-2 text-sm text-muted-foreground">
            Ingen registrerede kørsler.
          </p>
        )}
      </section>
    </div>
  );
}

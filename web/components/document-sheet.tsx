"use client";
import { useEffect, useState, useTransition, type ReactNode } from "react";
import Link from "next/link";
import { ExternalLink, FileText, LoaderCircle } from "lucide-react";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { documentDetails, reviewDocument } from "@/lib/document-actions";
import type { DocumentDetails } from "@/lib/documents";
import { blockLabel, bodiesOf } from "@/lib/meeting-blocks";
import {
  accessLabels,
  seriesLabels,
  sourceLink,
  evidenceLink,
  docDate,
  indexLabels,
} from "@/lib/document-labels";

const relationKinds: Record<string, string> = {
  case_document: "Lovgivningssag",
  meeting_document: "Møde",
  event_document: "Procedurehændelse",
  published_extract_of: "Offentliggjort uddrag af",
  proposes_to_amend: "Foreslået ændring af",
};
const confidence: Record<string, string> = {
  confirmed: "Bekræftet",
  probable: "Sandsynlig",
  possible: "Mulig",
};
const sources: Record<string, string> = {
  cellar: "CELLAR",
  register: "Rådets register",
  rss: "Rådets RSS",
  tracker: "EU Law Tracker",
  tracker_xml: "EU Law Tracker XML",
  reference_pdf: "Rådsdokument",
  parlament_at: "Østrigs parlament, EU-database",
};
function OfficialLink({
  url,
  children,
  allow = sourceLink,
}: {
  url: string | null;
  children: ReactNode;
  allow?: (value: string | null) => string | null;
}) {
  const href = allow(url);
  return href ? (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-baseline gap-1 text-primary underline underline-offset-2"
    >
      {children}
      <ExternalLink aria-hidden="true" className="size-3 shrink-0" />
    </a>
  ) : (
    <span>{children}</span>
  );
}
function Evidence({
  items,
}: {
  items: DocumentDetails["proof"] | DocumentDetails["sources"];
}) {
  return (
    <ul className="space-y-2 border-l pl-3">
      {items.map((s, i) => (
        <li key={i} className="break-words text-xs">
          <OfficialLink url={s.url} allow={evidenceLink}>
            {sources[s.source ?? ""] ?? s.source ?? "Kilde"}
          </OfficialLink>{" "}
          · {docDate(s.observed, true)}
          <div>{s.basis}</div>
          {s.locator && (
            <span className="text-muted-foreground">{s.locator}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
function Review({ id, onSaved }: { id: string; onSaved: () => void }) {
  const [reason, setReason] = useState(""),
    [message, setMessage] = useState(""),
    [pending, start] = useTransition();
  function submit(decision: "approved" | "rejected") {
    start(async () => {
      try {
        if (!(await reviewDocument(id, decision, reason))) {
          setMessage(
            "Vurderingen blev afvist. Kontrollér din adgang og begrundelse.",
          );
          return;
        }
        setMessage("Vurderingen er gemt.");
        onSaved();
      } catch {
        setMessage("Vurderingen kunne ikke gemmes.");
      }
    });
  }
  return (
    <div className="space-y-2">
      <label className="block text-xs">
        Begrundelse
        <input
          className="mt-1 block w-full rounded border bg-background p-2"
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <div className="flex gap-2">
        {(["approved", "rejected"] as const).map((choice) => (
          <Button
            key={choice}
            size="xs"
            variant="outline"
            disabled={pending || !reason.trim()}
            onClick={() => submit(choice)}
          >
            {choice === "approved" ? "Godkend relation" : "Afvis relation"}
          </Button>
        ))}
      </div>
      <p role="status">{message}</p>
    </div>
  );
}

export function DocumentSheet({
  id,
  onClose,
  summary,
}: {
  id: string;
  onClose: () => void;
  /** What the list already shows: short title, derived topic, sender and recipient. */
  summary?: {
    title: string;
    topic: string | null;
    from: string | null;
    to: string | null;
  };
}) {
  const [data, setData] = useState<DocumentDetails | null>(null),
    [error, setError] = useState(false),
    [revision, setRevision] = useState(0);
  useEffect(() => {
    let current = true;
    documentDetails(id)
      .then((result) => {
        if (current) {
          setError(false);
          setData(result);
        }
      })
      .catch(() => {
        if (current) setError(true);
      });
    return () => {
      current = false;
    };
  }, [id, revision]);
  const versions = [
    ...new Map(data?.versions.map((v) => [v.version_id, v])).values(),
  ];
  const cases = [
    ...new Set(data?.versions.flatMap((v) => (v.case_id ? [v.case_id] : []))),
  ];
  const observed = [...(data?.sources ?? []), ...(data?.proof ?? [])]
    .flatMap((s) => (s.observed ? [s.observed] : []))
    .sort()
    .at(-1);
  return (
    <Sheet
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <SheetContent
        className="w-full overflow-y-auto sm:max-w-2xl"
        aria-describedby="doc-description"
      >
        <SheetHeader className="border-b bg-muted/20 px-6 py-5">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <FileText className="size-4" />
            Dokumentdetaljer
          </div>
          <SheetTitle className="font-mono text-xl">{id}</SheetTitle>
          {summary && (
            <div className="space-y-1">
              <p className="text-base font-semibold">{summary.title}</p>
              <p className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
                {summary.topic && <span>Emne: {summary.topic}</span>}
                {summary.from && <span>Fra: {summary.from}</span>}
                {summary.to && <span>Til: {summary.to}</span>}
              </p>
            </div>
          )}
          <SheetDescription id="doc-description">
            {versions.find((v) => v.title)?.title ||
              "Versioner, sprogudgaver og kildebelæg"}
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-5 px-6 pb-6 text-sm">
          {error ? (
            <div role="alert">
              Dokumentdetaljer kunne ikke hentes.{" "}
              <Button
                variant="link"
                onClick={() => {
                  setError(false);
                  setRevision((n) => n + 1);
                }}
              >
                Prøv igen
              </Button>
            </div>
          ) : !data ? (
            <p role="status" className="flex items-center gap-2">
              <LoaderCircle className="size-4 animate-spin" />
              Henter dokumentdetaljer…
            </p>
          ) : !versions.length ? (
            <p>Ingen tilgængelig dokumentversion.</p>
          ) : (
            <>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
                <dt className="text-muted-foreground">Dokumenttype</dt>
                <dd>
                  {versions[0]?.series} ·{" "}
                  {seriesLabels[versions[0]?.series ?? ""] ??
                    "Officiel dokumentserie"}
                </dd>
                <dt className="text-muted-foreground">Senest observeret</dt>
                <dd>{docDate(observed, true)}</dd>
                <dt className="text-muted-foreground">Tilknyttede sager</dt>
                <dd>
                  {cases.map((c) => (
                    <Link
                      href={"/sag/" + encodeURIComponent(c)}
                      className="mr-2 underline"
                      key={c}
                    >
                      {c}
                    </Link>
                  ))}
                </dd>
              </dl>
              <h3 className="font-semibold">Versioner og sprogudgaver</h3>
              {versions.map((v) => {
                const ed = data.editions.filter(
                  (e) => e.version_id === v.version_id,
                );
                const related = data.relations.filter(
                  (r) => r.version_id === v.version_id,
                );
                const evidence = data.sources.filter(
                  (s) =>
                    s.entity_key === v.version_id ||
                    ed.some(
                      (e) =>
                        s.entity_key === e.edition_id ||
                        s.entity_key === e.file_id,
                    ),
                );
                // One entry per case and meeting date (consolidated block).
                const linked = new Set(
                  data.meetings
                    .filter((m) => m.version_id === v.version_id)
                    .map((m) => m.block_id),
                );
                return (
                  <section
                    key={v.version_id}
                    className="space-y-3 rounded-lg border p-4"
                  >
                    <h4 className="font-mono font-semibold">{v.version_id}</h4>
                    <div className="text-xs text-muted-foreground">
                      {docDate(v.document_date)} ·{" "}
                      {accessLabels[v.access ?? "unknown"]}
                      {v.markings && v.markings.length > 0
                        ? " · Mærkning: " + v.markings.join(", ")
                        : ""}
                      {v.category ? " · " + v.category : ""}
                    </div>
                    <p>{v.title || "Titel ikke oplyst"}</p>
                    {ed.length ? (
                      <ul className="divide-y border-y">
                        {ed.map((e) => (
                          <li
                            key={e.file_id ?? e.edition_id}
                            className="space-y-0.5 py-2 text-xs"
                          >
                            <span className="font-semibold">
                              {e.language?.toUpperCase()}
                            </span>{" "}
                            · {accessLabels[e.access ?? "unknown"]} ·{" "}
                            {indexLabels[e.index_status ?? ""] ?? "Uafklaret"}{" "}
                            {e.component && (
                              <span className="font-mono">{e.component}</span>
                            )}
                            {e.has_published_file &&
                              ["da", "en"].includes(e.language ?? "") &&
                              sourceLink(e.url) && (
                                <div>
                                  <OfficialLink url={e.url}>
                                    {e.release_kind === "partial"
                                      ? "Åbn offentliggjort del"
                                      : "Åbn originalfil"}{" "}
                                    ({e.language?.toUpperCase()})
                                  </OfficialLink>
                                </div>
                              )}
                            {e.error_detail && (
                              <div className="break-words text-warning-ink">
                                {e.error_detail}
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-xs text-muted-foreground">
                        Ingen registrerede sprogudgaver.
                      </p>
                    )}
                    <details>
                      <summary className="cursor-pointer font-medium">
                        Tilknyttede møder ({linked.size})
                      </summary>
                      {linked.size ? (
                        <ul className="space-y-1 py-2">
                          {Array.from(linked).map((m) => {
                            const block = data.meetingDetails.find(
                              (d) => d.block_id === m,
                            );
                            const bodies = bodiesOf(block?.bodies ?? null);
                            const link = bodies
                              .flatMap((b) => b.registrations)
                              .map((r) => r.source_url)
                              .find((u) => sourceLink(u));
                            return (
                              <li key={m}>
                                <OfficialLink url={link ?? null}>
                                  {blockLabel(bodies) || m}
                                </OfficialLink>{" "}
                                · {docDate(block?.meeting_date)}
                                {block?.case_id && (
                                  <span className="text-muted-foreground">
                                    {" "}
                                    · {block.case_id}
                                  </span>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      ) : (
                        <p className="py-2 text-xs">
                          Ingen registreret mødetilknytning.
                        </p>
                      )}
                    </details>
                    <details>
                      <summary className="cursor-pointer font-medium">
                        Relationer og tilknytningsgrundlag ({related.length})
                      </summary>
                      <ul className="space-y-3 pt-2">
                        {related.map((r) => (
                          <li
                            key={r.relation_id}
                            className="space-y-2 break-words"
                          >
                            <div className="text-xs font-semibold">
                              {relationKinds[r.kind ?? ""] ?? r.kind} ·{" "}
                              {r.accepted === false
                                ? "Afvist"
                                : (confidence[r.confidence ?? ""] ??
                                  "Uafklaret")}
                            </div>
                            <div className="text-xs">
                              {r.case_id ??
                                r.meeting_id ??
                                r.event_id ??
                                r.related_version ??
                                r.target_uri}
                            </div>
                            <Evidence
                              items={data.proof.filter(
                                (p) => p.relation_id === r.relation_id,
                              )}
                            />
                            {data.canReview && r.relation_id && (
                              <Review
                                id={r.relation_id}
                                onSaved={() => setRevision((n) => n + 1)}
                              />
                            )}
                          </li>
                        ))}
                      </ul>
                    </details>
                    <details>
                      <summary className="cursor-pointer font-medium">
                        Kildeobservationer ({evidence.length})
                      </summary>
                      <div className="pt-2">
                        <Evidence items={evidence} />
                      </div>
                    </details>
                  </section>
                );
              })}
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

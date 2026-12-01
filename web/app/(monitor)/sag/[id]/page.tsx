import Link from "next/link";
import { Suspense } from "react";
import { LinkPending } from "@/components/link-pending";
import { SectionSkeleton } from "@/components/page-skeleton";
import { notFound } from "next/navigation";
import { ExternalLink } from "lucide-react";
import { getClient } from "@/lib/server";
import { caseName, caseUrl, cleanParams, status, date } from "@/lib/format";
import { Documents } from "@/components/documents";
import { Meetings } from "@/components/meetings";
import { Coverage } from "@/components/coverage";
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
  const p = cleanParams(await searchParams),
    tab = p.fane || "overblik";
  const db = await getClient();
  const { data: c, error } = await db
    .from("monitor_cases")
    .select("*")
    .eq("case_id", id)
    .maybeSingle();
  if (error) throw Error("Sagen kunne ikke hentes");
  if (!c) notFound();
  const details = c.details as {
    institutions?: { header: string; properties?: { value?: string }[] }[];
    celex?: string;
    commission_reference?: string;
  } | null;
  const bodies =
    details?.institutions
      ?.find((i) => i.header === "Council of the European Union")
      ?.properties?.map((x) => x.value)
      .filter(Boolean) ?? [];
  const ref = id.match(/^(\d+)\/(\d+)\(/);
  const alias = ref ? ref[1] + "_" + Number(ref[2]) : "";
  return (
    <>
      <div>
        <div className="mb-2 flex items-center gap-3">
          <span className="section-label">{id}</span>
          <span className="tag">{status(c.details)}</span>
        </div>
        <h1>{caseName(id, c.short_title || c.title)}</h1>
      </div>
      <nav className="tabs" aria-label="Sagens faner">
        {Object.entries({
          overblik: "Overblik",
          dokumenter: "Dokumenter",
          moeder: "Møder",
          datakilder: "Datakilder",
        }).map(([k, label]) => (
          <Link
            key={k}
            href={caseUrl(id, k)}
            aria-current={tab === k ? "page" : undefined}
            className="inline-flex items-center gap-1.5"
          >
            {label}
            <LinkPending className="ml-0" />
          </Link>
        ))}
      </nav>
      {tab === "dokumenter" ? (
        <Suspense key={tab} fallback={<SectionSkeleton rows={10} />}>
          <Documents
            caseId={id}
            unlinked={p.udenMoede === "1"}
            initialDocument={p.dokument}
          />
        </Suspense>
      ) : tab === "moeder" ? (
        <Suspense key={tab} fallback={<SectionSkeleton rows={8} />}>
          <Meetings caseId={id} params={p} />
        </Suspense>
      ) : tab === "datakilder" ? (
        <Suspense key={tab} fallback={<SectionSkeleton rows={6} />}>
          <Coverage caseId={id} />
        </Suspense>
      ) : (
        <section className="panel">
          <h2 className="panel-head">Sagsoplysninger</h2>
          <dl className="grid gap-4 p-5">
            {[
              ["Officiel titel", c.title],
              ["Interinstitutionelt sagsnummer", id],
              ["Kommissionsreference", details?.commission_reference],
              ["CELEX", details?.celex],
              ["Ansvarlige rådsorganer", bodies.join(" · ")],
              ["Seneste vellykkede opdatering", date(c.last_success, true)],
            ].map(([a, b]) => (
              <div key={a} className="grid gap-1 sm:grid-cols-[210px_1fr]">
                <dt className="subtle">{a}</dt>
                <dd>{b || "Ikke oplyst"}</dd>
              </div>
            ))}
          </dl>
          <div className="flex flex-wrap gap-5 border-t p-5">
            {[
              ["EUR-Lex", "https://eur-lex.europa.eu/procedure/EN/" + alias],
              [
                "EU Law Tracker",
                "https://law-tracker.europa.eu/procedure/" + alias + "?lang=en",
              ],
            ].map(([label, url]) => (
              <a
                className="textlink inline-flex items-center gap-1"
                key={label}
                href={url}
              >
                {label}
                <ExternalLink size={13} />
              </a>
            ))}
            <Link
              className="textlink"
              href={"/soeg?sag=" + encodeURIComponent(id)}
            >
              Søg i sagen
            </Link>
          </div>
        </section>
      )}
    </>
  );
}

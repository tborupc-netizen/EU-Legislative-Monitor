import { blockLabel, bodiesOf } from "@/lib/meeting-blocks";
import Link from "next/link";
import type { ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ExternalLink,
  FileText,
  ListFilter,
  Search as SearchIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getClient } from "@/lib/server";

import { caseName, disclosures, type Params } from "@/lib/format";
import { sourceLink } from "@/lib/document-labels";
const groupsPerPage = 8,
  hitsPerGroup = 3;
const selectStyle =
  "h-9 min-w-0 w-full rounded-md border bg-background px-2.5 text-sm shadow-xs";
const navStyle =
  "inline-flex min-h-9 items-center gap-1.5 rounded-md border bg-background px-3 text-sm font-medium hover:bg-muted";

function searchLink(params: Params, changes: Params) {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...params, ...changes })) {
    if (value) query.set(name, value);
  }
  return "/soeg?" + query.toString();
}

function pageNumber(value: string | undefined) {
  const page = Number(value || 1);
  return Number.isSafeInteger(page) && page >= 1 && page <= 1_000_000
    ? page
    : 1;
}

function Field({ name, children }: { name: string; children: ReactNode }) {
  return (
    <label className="grid min-w-0 gap-1.5 text-xs font-medium">
      {name}
      {children}
    </label>
  );
}

function Snippet({ text }: { text: string }) {
  return (
    <p className="mt-1.5 break-words text-sm leading-relaxed text-foreground/85">
      {text.split(/(\[\[[\s\S]*?\]\])/g).map((part, index) =>
        part.startsWith("[[") && part.endsWith("]]") ? (
          <mark
            key={index}
            className="rounded-sm bg-amber-100 px-0.5 font-medium text-inherit"
          >
            {part.slice(2, -2)}
          </mark>
        ) : (
          part
        ),
      )}
    </p>
  );
}

function Hit({ value }: { value: unknown }) {
  if (typeof value !== "object" || value === null || !("version_id" in value))
    return null;
  const hit = value as Record<string, unknown>;
  const base = sourceLink(typeof hit.url === "string" ? hit.url : null);
  // PDF viewers that support RFC 8118 open the file on the matching physical page.
  const page =
    hit.url_kind === "file" && typeof hit.page === "number" ? hit.page : null;
  const url = base && page ? base.split("#")[0] + "#page=" + page : base;
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <strong className="text-foreground">{String(hit.version_id)}</strong>
        {typeof hit.language === "string" && (
          <span>{hit.language.toUpperCase()}</span>
        )}
        {typeof hit.component === "string" && <span>{hit.component}</span>}
        <span>
          {typeof hit.page === "number" ? "Side " + hit.page : "Metadata"}
        </span>
        <span>{disclosures[String(hit.access)] ?? "Uafklaret"}</span>
        {url && (
          <a
            className="inline-flex items-center gap-1 underline underline-offset-2"
            href={url}
            target="_blank"
            rel="noreferrer"
          >
            {page
              ? "Åbn PDF på side " + page
              : hit.url_kind === "file"
                ? "Åbn dokument"
                : "Åbn kilde"}
            <ExternalLink size={12} aria-hidden />
          </a>
        )}
      </div>
      {typeof hit.excerpt === "string" && <Snippet text={hit.excerpt} />}
    </li>
  );
}

function titleOf(hits: unknown): string | null {
  if (!Array.isArray(hits)) return null;
  for (const hit of hits)
    if (hit && typeof hit.title === "string") return hit.title;
  return null;
}

export async function Search({ params }: { params: Params }) {
  const db = await getClient();
  const term = params.q?.trim() || "";
  const page = pageNumber(params.side),
    hitPage = pageNumber(params.traefside);
  const base = params.dokument;
  const groupOffset = (page - 1) * groupsPerPage;
  const hitOffset = base ? (hitPage - 1) * hitsPerGroup : 0;
  const error =
    term.length > 512
      ? "Søgeteksten må højst være 512 tegn."
      : params.fra && params.til && params.fra > params.til
        ? "Fra-datoen skal ligge før eller på til-datoen."
        : null;
  // Suggestions are consolidated meeting dates (one per case and date); the filter also accepts a
  // single registration id.
  let meetingsQuery = db
    .from("monitor_meeting_blocks")
    .select("block_id,meeting_date,bodies")
    .order("meeting_date", { ascending: false, nullsFirst: false })
    .order("block_id")
    .limit(300);
  if (params.sag) meetingsQuery = meetingsQuery.eq("case_id", params.sag);
  const [cases, meetings, results] = await Promise.all([
    db
      .from("monitor_cases")
      .select("case_id,short_title,title")
      .order("case_id")
      .limit(1000),
    meetingsQuery,
    term && !error
      ? db.rpc("monitor_search", {
          p_query: term,
          p_case: params.sag || undefined,
          p_language: params.sprog || undefined,
          p_document_type: params.type || undefined,
          p_access: params.adgang || undefined,
          p_meeting: params.moede || undefined,
          p_date_from: params.fra || undefined,
          p_date_to: params.til || undefined,
          p_base_id: base || undefined,
          p_limit: base ? 1 : groupsPerPage + 1,
          p_offset: base ? 0 : groupOffset,
          p_hits_per_document: hitsPerGroup,
          p_hit_offset: hitOffset,
        })
      : null,
  ]);
  const rows = results?.data || [];
  const message =
    error ||
    (results?.error
      ? results.error.code === "22023" || results.error.code === "42601"
        ? "Kontrollér søgetekstens anførselstegn, parenteser og operatorer."
        : "Søgningen kunne ikke gennemføres. Kontrollér filtrene, og prøv igen."
      : null);
  const filters = [
    "sag",
    "type",
    "sprog",
    "adgang",
    "fra",
    "til",
    "moede",
  ].filter((key) => params[key]);
  const meetingOptions = new Map(
    (meetings.data ?? []).map((m) => [m.block_id, m]),
  );
  return (
    <div className="space-y-5">
      <form action="/soeg" method="get" className="space-y-3">
        <label className="sr-only" htmlFor="search-query">
          Søgetekst
        </label>
        <div className="flex gap-2">
          <div className="relative min-w-0 flex-1">
            <SearchIcon
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
              size={16}
              aria-hidden
            />
            <Input
              id="search-query"
              name="q"
              type="search"
              defaultValue={term}
              maxLength={512}
              required
              className="pl-9"
              placeholder="Søg i dokumenttekst, titel eller dokumentnummer"
              aria-describedby="search-grammar"
            />
          </div>
          <Button type="submit">Søg</Button>
        </div>
        <p id="search-grammar" className="text-xs text-muted-foreground">
          Brug anførselstegn om en eksakt frase. Kombinér ord med AND, OR, NOT
          og parenteser.
        </p>
        <details
          className="rounded-md border bg-background"
          open={filters.length > 0}
        >
          <summary className="cursor-pointer px-3 py-2 text-sm font-medium">
            <span className="inline-flex items-center gap-2 align-middle">
              <ListFilter size={15} aria-hidden />
              Filtre{filters.length > 0 && " (" + filters.length + ")"}
            </span>
          </summary>
          <div className="grid gap-3 border-t p-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field name="Lovgivningssag">
              <select
                className={selectStyle}
                name="sag"
                defaultValue={params.sag || ""}
              >
                <option value="">Alle lovgivningssager</option>
                {(cases.data || []).map((c) => (
                  <option key={c.case_id} value={c.case_id || ""}>
                    {c.case_id} ·{" "}
                    {caseName(c.case_id, c.short_title || c.title)}
                  </option>
                ))}
              </select>
            </Field>
            <Field name="Sprog">
              <select
                className={selectStyle}
                name="sprog"
                defaultValue={params.sprog || ""}
              >
                <option value="">Alle sprog</option>
                <option value="da">Dansk</option>
                <option value="en">Engelsk</option>
              </select>
            </Field>
            <Field name="Adgangsstatus">
              <select
                className={selectStyle}
                name="adgang"
                defaultValue={params.adgang || ""}
              >
                <option value="">Alle adgangsstatusser</option>
                {Object.entries(disclosures).map(([v, n]) => (
                  <option key={v} value={v}>
                    {n}
                  </option>
                ))}
              </select>
            </Field>
            <Field name="Dokumenttype">
              <Input
                name="type"
                defaultValue={params.type}
                placeholder="Fx ST, COM eller registerkategori"
              />
            </Field>
            <Field name="Dokumentdato fra">
              <Input name="fra" type="date" defaultValue={params.fra} />
            </Field>
            <Field name="Dokumentdato til">
              <Input name="til" type="date" defaultValue={params.til} />
            </Field>
            <div className="sm:col-span-2 lg:col-span-3">
              <Field name="Møde">
                <Input
                  name="moede"
                  list="meeting-search-list"
                  defaultValue={params.moede}
                  placeholder="Vælg et møde eller indtast møde-id"
                />
                <datalist id="meeting-search-list">
                  {Array.from(meetingOptions.values()).map(
                    (m) =>
                      m.block_id && (
                        <option key={m.block_id} value={m.block_id}>
                          {m.meeting_date} ·{" "}
                          {blockLabel(bodiesOf(m.bodies)) || m.block_id}
                        </option>
                      ),
                  )}
                </datalist>
              </Field>
            </div>
            {(cases.error || meetings.error) && (
              <p role="alert" className="text-sm">
                Nogle filterforslag kunne ikke hentes.
              </p>
            )}
          </div>
        </details>
      </form>
      {base && (
        <Link
          href={searchLink(params, {
            dokument: undefined,
            traefside: undefined,
          })}
          className={navStyle}
        >
          <ArrowLeft size={14} aria-hidden />
          Alle dokumenttræf
        </Link>
      )}
      {message ? (
        <p role="alert" className="rounded-md border p-4 text-sm">
          {message}
        </p>
      ) : (
        term && (
          <>
            <div className="flex items-center justify-between border-b pb-2">
              <h2 className="text-base font-semibold">Søgeresultater</h2>
              {!base && rows.length > 0 && (
                <span className="text-xs text-muted-foreground">
                  Dokument {groupOffset + 1}–
                  {groupOffset + Math.min(groupsPerPage, rows.length)}
                </span>
              )}
            </div>
            {!rows.length && (
              <p className="py-4 text-sm text-muted-foreground">
                Ingen træf på denne side med de valgte søgekriterier.
              </p>
            )}
            {rows.slice(0, groupsPerPage).map((row) => (
              <section
                key={row.base_id}
                aria-label={row.base_id}
                className="overflow-hidden rounded-md border"
              >
                <div className="flex items-start gap-3 border-b bg-muted/40 px-4 py-3">
                  <FileText
                    className="mt-0.5 shrink-0 text-muted-foreground"
                    size={16}
                    aria-hidden
                  />
                  <div className="min-w-0 flex-1">
                    <h3 className="text-sm font-semibold">{row.base_id}</h3>
                    <p className="break-words text-sm text-muted-foreground">
                      {titleOf(row.hits)}
                    </p>
                  </div>
                  <span className="whitespace-nowrap text-xs text-muted-foreground">
                    {row.hit_count} træf
                  </span>
                </div>
                <ol className="divide-y px-4">
                  {Array.isArray(row.hits) &&
                    row.hits.map((h, i) => (
                      <Hit key={hitOffset + i} value={h} />
                    ))}
                </ol>
                {(hitOffset > 0 ||
                  hitOffset + hitsPerGroup < row.hit_count) && (
                  <nav
                    aria-label={"Træf i " + row.base_id}
                    className="flex flex-wrap items-center gap-3 border-t px-4 py-2 text-xs"
                  >
                    <span>
                      {hitOffset + 1}–
                      {Math.min(hitOffset + hitsPerGroup, row.hit_count)} af{" "}
                      {row.hit_count}
                    </span>
                    {hitPage > 1 && base && (
                      <Link
                        className="underline"
                        href={searchLink(params, {
                          traefside: String(hitPage - 1),
                        })}
                      >
                        Forrige træf
                      </Link>
                    )}
                    {hitOffset + hitsPerGroup < row.hit_count && (
                      <Link
                        aria-label={"Flere træf i " + row.base_id}
                        className="inline-flex items-center gap-1 font-medium underline"
                        href={searchLink(params, {
                          dokument: row.base_id,
                          traefside: String(base ? hitPage + 1 : 2),
                        })}
                      >
                        Flere træf
                        <ArrowRight size={12} aria-hidden />
                      </Link>
                    )}
                  </nav>
                )}
              </section>
            ))}
            {!base && (page > 1 || rows.length > groupsPerPage) && (
              <nav
                aria-label="Resultatsider"
                className="flex justify-between gap-2"
              >
                {page > 1 && (
                  <Link
                    className={navStyle}
                    href={searchLink(params, { side: String(page - 1) })}
                  >
                    <ArrowLeft size={14} aria-hidden />
                    Forrige dokumenter
                  </Link>
                )}
                {rows.length > groupsPerPage && (
                  <Link
                    className={navStyle}
                    href={searchLink(params, { side: String(page + 1) })}
                  >
                    Næste dokumenter
                    <ArrowRight size={14} aria-hidden />
                  </Link>
                )}
              </nav>
            )}
          </>
        )
      )}
    </div>
  );
}

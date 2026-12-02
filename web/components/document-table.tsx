"use client";
import { Fragment, useMemo, useState } from "react";
import {
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  EyeOff,
  FileText,
  Lock,
  Search,
  Send,
  Sparkles,
} from "lucide-react";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { docDate, translateSubject } from "@/lib/document-labels";
import {
  documentType,
  senderFromTitle,
  shortTitle,
  toneClass,
  topicOf,
} from "@/lib/present";
import type { DocumentGroup } from "@/lib/documents";
import { DocumentSheet } from "./document-sheet";

type Version = DocumentGroup["versions"][number];
type Release = Version["releases"][number];

const PAGE = 25;
/** Series filter groups, coarse enough for a quick look. */
const groupsOfSeries: Record<string, string[]> = {
  ST: ["ST"],
  WK: ["WK"],
  CM: ["CM"],
  KOM: ["COM", "SWD", "SEC", "JOIN"],
};

/** What the reader needs to identify a document at a glance. Derived values are marked as such. */
export function describe(group: { versions: Version[] }) {
  const latest = group.versions[0];
  // The main text (INIT or REV) names the document; addenda and corrigenda come after it.
  const main = [
    ...group.versions.filter((v) => !/\b(ADD|COR)\b/.test(v.label)),
    ...group.versions,
  ];
  const header = main.find((v) => v.header)?.header ?? null;
  const raw = header?.subject || main.find((v) => v.title)?.title || "";
  const subject = translateSubject(
    group.versions.find((v) => v.subject)?.subject ?? null,
  );
  const short = shortTitle(raw);
  const title =
    short || (raw ? "Forslagets tekst" : subject || "Titel ikke oplyst");
  const topic =
    topicOf(short) ?? topicOf(subject) ?? header?.kind ?? topicOf(raw);
  const from = header?.from ?? senderFromTitle(short);
  return {
    type: documentType(latest.type),
    title,
    fullTitle: raw,
    topic,
    from,
    fromDerived: !header?.from && Boolean(from),
    to: header?.to ?? null,
  };
}

function TypeBadge({ series }: { series: string }) {
  const t = documentType(series);
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={
            "inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-semibold " +
            toneClass[t.tone]
          }
        >
          <span className="font-mono">{series}</span>
          <span className="font-medium">{t.short}</span>
        </span>
      </TooltipTrigger>
      <TooltipContent>{t.label}</TooltipContent>
    </Tooltip>
  );
}

function PdfLinks({ releases, id }: { releases: Release[]; id: string }) {
  const byLanguage = ["en", "da"].flatMap((lang) => {
    const files = releases.filter((r) => r.language === lang);
    return files.map((f, i) => ({ ...f, part: files.length > 1 ? i + 1 : 0 }));
  });
  return (
    <span className="flex flex-wrap gap-1.5">
      {byLanguage.map((f) => (
        <a
          key={f.url}
          href={f.url}
          target="_blank"
          rel="noreferrer"
          aria-label={
            "Åbn PDF på " +
            (f.language === "da" ? "dansk" : "engelsk") +
            " – " +
            id +
            (f.part ? " del " + f.part : "") +
            (f.kind === "partial" ? " (offentliggjort del)" : "")
          }
          className="inline-flex items-center gap-1 rounded-md border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
        >
          <FileText className="size-3.5" aria-hidden="true" />
          {f.language.toUpperCase()}
          {f.part ? " " + f.part : ""}
          {f.kind === "partial" ? " (del)" : ""}
        </a>
      ))}
    </span>
  );
}

/** Access in words with an icon; never colour alone. */
export function Availability({
  versions,
  compact = false,
}: {
  versions: Version[];
  compact?: boolean;
}) {
  const latest = versions[0];
  const published = versions.find((v) => v.releases.length);
  if (published)
    return (
      <span className="grid justify-items-start gap-1">
        <PdfLinks releases={published.releases} id={published.id} />
        {!compact && published !== latest && (
          <span className="text-[11px] text-muted-foreground">
            Fra {published.label}. Nyeste version er ikke offentliggjort.
          </span>
        )}
      </span>
    );
  const state: Record<
    string,
    { icon: typeof Lock; label: string; className: string }
  > = {
    not_public: {
      icon: Lock,
      label: "Ikke offentlig",
      className: "border-slate-300 bg-slate-100 text-slate-800",
    },
    partial: {
      icon: EyeOff,
      label: "Delvist offentlig",
      className: "border-amber-300 bg-amber-50 text-amber-900",
    },
    public: {
      icon: FileText,
      label: "Offentlig, intet direkte link",
      className: "border-emerald-200 bg-white text-emerald-800",
    },
    unknown: {
      icon: EyeOff,
      label: "Ikke offentliggjort",
      className: "border-dashed border-slate-300 bg-white text-slate-600",
    },
  };
  const s = state[latest.access] ?? state.unknown;
  const Icon = s.icon;
  return (
    <span
      className={
        "inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-2 py-1 text-xs font-medium " +
        s.className
      }
      title={
        latest.access === "unknown"
          ? "Ingen offentliggjort fil er fundet i kilderne. Det betyder ikke nødvendigvis, at dokumentet er lukket."
          : undefined
      }
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {s.label}
    </span>
  );
}

function meetingDay(value: string) {
  return value
    ? new Intl.DateTimeFormat("da-DK", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      }).format(new Date(value + "T12:00:00Z"))
    : "Dato uafklaret";
}

function MeetingChip({ versions }: { versions: Version[] }) {
  const all = [
    ...new Map(
      versions.flatMap((v) => v.meetings).map((m) => [m.id, m]),
    ).values(),
  ].sort((a, b) => b.date.localeCompare(a.date));
  if (!all.length)
    return <span className="text-xs text-muted-foreground">—</span>;
  const m = all[0];
  return (
    <span
      className="inline-flex items-center gap-1 whitespace-nowrap text-xs"
      title={all.map((x) => meetingDay(x.date) + " · " + x.body).join("\n")}
    >
      <CalendarDays className="size-3.5 text-teal-700" aria-hidden="true" />
      {meetingDay(m.date)}
      {all.length > 1 && (
        <span className="text-muted-foreground">+{all.length - 1}</span>
      )}
    </span>
  );
}

export function DocumentTable({
  groups,
  unlinked,
  initialDocument,
}: {
  groups: DocumentGroup[];
  unlinked: boolean;
  initialDocument?: string;
}) {
  const [query, setQuery] = useState(""),
    [series, setSeries] = useState(""),
    [access, setAccess] = useState(""),
    [onlyLoose, setOnlyLoose] = useState(unlinked),
    [onlyNew, setOnlyNew] = useState(false),
    [page, setPage] = useState(0),
    [expanded, setExpanded] = useState<string[]>([]),
    [selected, setSelected] = useState<string | null>(
      groups.some((g) => g.id === initialDocument) ? initialDocument! : null,
    );
  const described = useMemo(
    () => new Map(groups.map((g) => [g.id, describe(g)] as const)),
    [groups],
  );
  const present = useMemo(() => {
    const types = new Set(groups.flatMap((g) => g.versions.map((v) => v.type)));
    return Object.entries(groupsOfSeries).filter(([, list]) =>
      list.some((t) => types.has(t)),
    );
  }, [groups]);
  const data = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("da");
    const allowed = series ? groupsOfSeries[series] : null;
    return groups
      .flatMap((group) => {
        const versions = onlyLoose
          ? group.versions.filter((v) => !v.meetings.length)
          : group.versions;
        if (!versions.length) return [];
        const d = described.get(group.id)!;
        const published = versions.some((v) => v.releases.length);
        if (allowed && !allowed.includes(versions[0].type)) return [];
        if (access === "open" && !published) return [];
        if (access === "closed" && published) return [];
        if (onlyNew && !versions.some((v) => v.isNew)) return [];
        const haystack = [
          group.id,
          d.title,
          d.fullTitle,
          d.topic,
          d.from,
          d.to,
          ...versions.map((v) => v.id + " " + v.title),
        ]
          .join(" ")
          .toLocaleLowerCase("da");
        if (needle && !haystack.includes(needle)) return [];
        return [{ id: group.id, versions }];
      })
      .sort(
        (a, b) =>
          b.versions[0].date.localeCompare(a.versions[0].date) ||
          b.id.localeCompare(a.id, "da", { numeric: true }),
      );
  }, [groups, described, query, series, access, onlyLoose, onlyNew]);
  const pages = Math.max(1, Math.ceil(data.length / PAGE));
  const current = Math.min(page, pages - 1);
  const shown = data.slice(current * PAGE, current * PAGE + PAGE);
  const field = "h-9 rounded-md border bg-background px-2 text-sm";
  function reset<T>(set: (v: T) => void) {
    return (v: T) => {
      set(v);
      setPage(0);
    };
  }
  return (
    <TooltipProvider>
      <section aria-label="Dokumentoversigt" className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-48 max-w-sm grow">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <Input
              aria-label="Søg i dokumenter"
              placeholder="Søg i titel, nummer, afsender…"
              className="pl-9"
              value={query}
              onChange={(e) => reset(setQuery)(e.target.value)}
            />
          </div>
          <select
            className={field}
            aria-label="Dokumenttype"
            value={series}
            onChange={(e) => reset(setSeries)(e.target.value)}
          >
            <option value="">Alle typer</option>
            {present.map(([k]) => (
              <option key={k} value={k}>
                {k === "KOM"
                  ? "Kommissionen"
                  : k + " · " + documentType(k).short}
              </option>
            ))}
          </select>
          <select
            className={field}
            aria-label="Adgang"
            value={access}
            onChange={(e) => reset(setAccess)(e.target.value)}
          >
            <option value="">Alle</option>
            <option value="open">Med offentlig PDF</option>
            <option value="closed">Uden offentlig PDF</option>
          </select>
          <label className="flex items-center gap-1.5 text-sm">
            <input
              type="checkbox"
              checked={onlyNew}
              onChange={(e) => reset(setOnlyNew)(e.target.checked)}
            />
            Kun nye
          </label>
          <label className="flex items-center gap-1.5 text-sm">
            <input
              type="checkbox"
              checked={onlyLoose}
              onChange={(e) => reset(setOnlyLoose)(e.target.checked)}
            />
            Kun uden mødetilknytning
          </label>
        </div>
        <div className="overflow-x-auto rounded-lg border bg-white">
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/60">
                <TableHead>Dokument</TableHead>
                <TableHead className="hidden w-28 md:table-cell">
                  Dato
                </TableHead>
                <TableHead className="hidden w-32 md:table-cell">
                  Møde
                </TableHead>
                <TableHead className="hidden w-44 md:table-cell">
                  Tekst
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((row) => {
                const d = described.get(row.id)!;
                const open = expanded.includes(row.id);
                const isNew = row.versions.some((v) => v.isNew);
                return (
                  <Fragment key={row.id}>
                    <TableRow
                      className="align-top"
                      data-testid="document-row"
                      data-base={row.id}
                      data-versions={row.versions.length}
                    >
                      <TableCell className="whitespace-normal py-2.5 md:min-w-72">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <TypeBadge series={row.versions[0].type} />
                          {row.versions[0].markings.length > 0 && (
                            <span
                              className="tag"
                              data-testid="marking"
                              title="Rådets distributionsmærkning. Siger ikke i sig selv, om dokumentet er offentligt."
                            >
                              {row.versions[0].markings.join(", ")}
                            </span>
                          )}
                          {d.topic && (
                            <span
                              className="rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium text-foreground/80"
                              title="Udledt af titel eller dokumenthoved"
                            >
                              {d.topic}
                            </span>
                          )}
                          {isNew && (
                            <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-600 px-2 py-0.5 text-[11px] font-semibold text-white">
                              <Sparkles className="size-3" aria-hidden="true" />
                              Ny
                            </span>
                          )}
                        </div>
                        <p
                          className="mt-1 line-clamp-2 text-sm leading-5 font-semibold"
                          title={d.fullTitle || d.title}
                        >
                          {d.title}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
                          <button
                            type="button"
                            className="font-mono text-primary hover:underline"
                            onClick={() => setSelected(row.id)}
                          >
                            {row.id}
                          </button>
                          {(d.from || d.to) && (
                            <span
                              className="inline-flex items-center gap-1"
                              title={
                                d.fromDerived
                                  ? "Afsender udledt af titlen"
                                  : "Fra dokumentets forside"
                              }
                            >
                              <Send className="size-3" aria-hidden="true" />
                              {d.from ?? "?"}
                              {d.to ? " → " + d.to : ""}
                            </span>
                          )}
                          {row.versions.length > 1 ? (
                            <button
                              type="button"
                              aria-expanded={open}
                              aria-label={
                                (open ? "Skjul" : "Vis") +
                                " versioner for " +
                                row.id
                              }
                              className="inline-flex items-center gap-0.5 hover:text-foreground"
                              onClick={() =>
                                setExpanded((prev) =>
                                  open
                                    ? prev.filter((id) => id !== row.id)
                                    : [...prev, row.id],
                                )
                              }
                            >
                              {open ? (
                                <ChevronDown className="size-3.5" />
                              ) : (
                                <ChevronRight className="size-3.5" />
                              )}
                              {row.versions.length} versioner
                            </button>
                          ) : (
                            <span>{row.versions[0].label}</span>
                          )}
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs md:hidden">
                          <span>{docDate(row.versions[0].date)}</span>
                          <MeetingChip versions={row.versions} />
                          <Availability versions={row.versions} compact />
                        </div>
                      </TableCell>
                      <TableCell className="hidden py-2.5 text-xs whitespace-nowrap md:table-cell">
                        {docDate(row.versions[0].date)}
                      </TableCell>
                      <TableCell className="hidden py-2.5 md:table-cell">
                        <MeetingChip versions={row.versions} />
                      </TableCell>
                      <TableCell className="hidden py-2.5 md:table-cell">
                        <Availability versions={row.versions} />
                      </TableCell>
                    </TableRow>
                    {open &&
                      row.versions.map((v) => (
                        <TableRow
                          key={v.id}
                          className="bg-muted/30"
                          data-testid="version-row"
                          data-version={v.id}
                        >
                          <TableCell className="py-2 pl-8 text-xs whitespace-normal">
                            <span className="font-mono">{v.id}</span>
                            {v.markings.length > 0 && (
                              <span className="tag ms-2" title="Rådets distributionsmærkning">
                                {v.markings.join(", ")}
                              </span>
                            )}
                            {v.isNew && (
                              <span className="ms-2 font-semibold text-emerald-700">
                                Ny
                              </span>
                            )}
                            <div className="mt-1 flex flex-wrap items-center gap-3 md:hidden">
                              <span>{docDate(v.date)}</span>
                              <Availability versions={[v]} compact />
                            </div>
                          </TableCell>
                          <TableCell className="hidden py-2 text-xs md:table-cell">
                            {docDate(v.date)}
                          </TableCell>
                          <TableCell className="hidden py-2 md:table-cell">
                            <MeetingChip versions={[v]} />
                          </TableCell>
                          <TableCell className="hidden py-2 md:table-cell">
                            <Availability versions={[v]} compact />
                          </TableCell>
                        </TableRow>
                      ))}
                  </Fragment>
                );
              })}
              {!data.length && (
                <TableRow>
                  <TableCell
                    colSpan={4}
                    className="h-24 text-center text-muted-foreground"
                  >
                    Ingen dokumenter matcher.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span data-testid="document-count">{data.length} dokumenter</span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="icon-sm"
              aria-label="Forrige side"
              disabled={current === 0}
              onClick={() => setPage(current - 1)}
            >
              <ChevronLeft />
            </Button>
            <span>
              Side {current + 1} af {pages}
            </span>
            <Button
              variant="outline"
              size="icon-sm"
              aria-label="Næste side"
              disabled={current >= pages - 1}
              onClick={() => setPage(current + 1)}
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
        {selected && (
          <DocumentSheet
            key={selected}
            id={selected}
            onClose={() => setSelected(null)}
            summary={described.get(selected)}
          />
        )}
      </section>
    </TooltipProvider>
  );
}

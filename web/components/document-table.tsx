"use client";
import { useMemo, useState } from "react";
import {
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  EyeOff,
  Lock,
  Search,
  Send,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { docDate, translateSubject } from "@/lib/document-labels";
import { relativeDay, shortDate } from "@/lib/format";
import {
  documentType,
  isFileLabel,
  readableTitle,
  senderFromTitle,
  topicOf,
  versionNumber,
} from "@/lib/present";
import type { DocumentGroup, MeetingGroupInfo } from "@/lib/documents";
import {
  Mark,
  SeriesChip,
  SpineDate,
  SpineDot,
  spineRow,
} from "@/components/marks";
import { DocumentSheet } from "./document-sheet";

type Version = DocumentGroup["versions"][number];
type Release = Version["releases"][number];

/** Feed entries per page: one entry is a document under one meeting. */
const PAGE = 25;
/** The group of documents without a meeting association. */
const LOOSE = "uden-moede";
/** Series filter groups, coarse enough for a quick look. */
const groupsOfSeries: Record<string, string[]> = {
  ST: ["ST"],
  WK: ["WK"],
  CM: ["CM"],
  KOM: ["COM", "SWD", "SEC", "JOIN"],
};
const seriesName = (k: string) =>
  k === "KOM" ? "Kommissionen" : documentType(k).short;

/** What the reader needs to identify a document at a glance. Derived values are marked as such. */
export function describe(group: { id: string; versions: Version[] }) {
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
  const short = readableTitle(raw);
  // Without any title the formatted number stands in; never the file name.
  const title =
    short ||
    (raw && !isFileLabel(raw) ? "Forslagets tekst" : "") ||
    subject ||
    group.id;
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
          className="relative z-10 inline-block rounded-sm border border-published-line bg-published px-2 py-0.5 text-xs whitespace-nowrap text-fresh-ink hover:underline"
        >
          {f.language.toUpperCase()}
          {f.part ? " " + f.part : ""}
          {f.kind === "partial" ? " (del)" : ""}
        </a>
      ))}
    </span>
  );
}

/** Access in words; never colour alone. A published text links to the PDF. */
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
      <span className="grid justify-items-end gap-1">
        <PdfLinks releases={published.releases} id={published.id} />
        {!compact && published !== latest && (
          <span className="text-[11px] text-faint">
            Fra {published.label}. Nyeste version er ikke offentliggjort.
          </span>
        )}
      </span>
    );
  const state: Record<string, { icon: typeof Lock | null; label: string }> = {
    not_public: { icon: Lock, label: "Ikke offentlig" },
    partial: { icon: EyeOff, label: "Delvist offentlig" },
    public: { icon: null, label: "Offentlig, intet direkte link" },
    unknown: { icon: null, label: "Ikke offentliggjort" },
  };
  const s = state[latest.access] ?? state.unknown;
  const Icon = s.icon;
  return (
    <span
      className="inline-flex items-center gap-1 rounded-sm border border-dashed border-unpublished-line px-2 py-0.5 text-xs whitespace-nowrap text-faint"
      title={
        latest.access === "unknown"
          ? "Ingen offentliggjort fil er fundet i kilderne. Det betyder ikke nødvendigvis, at dokumentet er lukket."
          : undefined
      }
    >
      {Icon && <Icon className="size-3" aria-hidden="true" />}
      {s.label}
    </span>
  );
}

function MeetingChip({ versions }: { versions: Version[] }) {
  const all = [
    ...new Map(
      versions.flatMap((v) => v.meetings).map((m) => [m.id, m]),
    ).values(),
  ].sort((a, b) => b.date.localeCompare(a.date));
  if (!all.length)
    return <span className="text-xs text-faint">Uden møde</span>;
  return (
    <span
      className="inline-flex items-center gap-1 text-xs whitespace-nowrap"
      title={all.map((x) => shortDate(x.date) + " · " + x.body).join("\n")}
    >
      <CalendarDays className="size-3.5 text-faint" aria-hidden="true" />
      {shortDate(all[0].date)}
      {all.length > 1 && <span className="text-faint">+{all.length - 1}</span>}
    </span>
  );
}

type Row = {
  key: string;
  base: string;
  /** Every version of the document (only those without a meeting under "Uden møde"). */
  versions: Version[];
  /** The versions associated with this group's meeting, newest first. */
  linked: Version[];
};
type FeedGroup = { key: string; info: MeetingGroupInfo | null; rows: Row[] };
export type NextMeetingSummary = {
  block: string | null;
  date: string;
  kind: string;
  forum: string;
} | null;

/** A filter toggle: a real checkbox that looks like a button. */
function Toggle({
  label,
  name,
  checked,
  onChange,
}: {
  label: string;
  name: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="relative inline-flex h-9 cursor-pointer items-center rounded-md border border-input px-3 text-[13px] whitespace-nowrap select-none hover:bg-surface-hover has-checked:border-brand has-checked:bg-brand-tint has-checked:font-medium has-focus-visible:outline-2 has-focus-visible:outline-ring">
      {/* A real checkbox, invisible on top of the button, so clicks and keys reach the input itself. */}
      <input
        type="checkbox"
        className="absolute inset-0 m-0 cursor-pointer appearance-none opacity-0"
        aria-label={name}
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      {label}
    </label>
  );
}

/** Rows of the right column that also work as filters. */
function FilterRow({
  pressed,
  onClick,
  children,
  count,
}: {
  pressed: boolean;
  onClick: () => void;
  children: React.ReactNode;
  count: number;
}) {
  return (
    <li className="border-b border-line-soft">
      <button
        type="button"
        aria-pressed={pressed}
        onClick={onClick}
        className={cn(
          "flex w-full items-center justify-between gap-2 py-1.5 text-left text-sm hover:text-brand-ink",
          pressed && "font-semibold text-brand-ink",
        )}
      >
        <span className="flex items-center gap-2">{children}</span>
        <span className="text-faint">{count}</span>
      </button>
    </li>
  );
}

const levels: Record<string, string> = {
  probable: "Sandsynlig behandling",
  possible: "Mulig behandling",
};

export function DocumentTable({
  groups,
  blocks,
  unlinked,
  initialDocument,
  next,
  today,
}: {
  groups: DocumentGroup[];
  blocks: Record<string, MeetingGroupInfo>;
  unlinked: boolean;
  initialDocument?: string;
  next: NextMeetingSummary;
  today: string;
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
  // The right column: counts over all documents of the case, independent of the filters.
  const totals = useMemo(() => {
    const bySeries: Record<string, number> = {};
    let published = 0;
    for (const g of groups) {
      const k = Object.keys(groupsOfSeries).find((s) =>
        groupsOfSeries[s].includes(g.versions[0].type),
      );
      if (k) bySeries[k] = (bySeries[k] ?? 0) + 1;
      if (g.versions.some((v) => v.releases.length)) published++;
    }
    const atNext = next?.block
      ? groups.filter((g) =>
          g.versions.some((v) => v.meetings.some((m) => m.id === next.block)),
        ).length
      : 0;
    return { bySeries, published, closed: groups.length - published, atNext };
  }, [groups, next]);
  // Filters work per base document, as in the earlier table; the count is of base documents.
  const data = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("da");
    const allowed = series ? groupsOfSeries[series] : null;
    return groups.flatMap((group) => {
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
    });
  }, [groups, described, query, series, access, onlyLoose, onlyNew]);
  // The feed: each document under every meeting one of its versions is associated with, and the
  // versions without a meeting under "Uden mødetilknytning". Newest meetings first.
  const feed = useMemo(() => {
    const rows = new Map<string, Row[]>();
    for (const doc of data) {
      const linked = new Map<string, Version[]>();
      for (const v of doc.versions) {
        const keys = v.meetings.length ? v.meetings.map((m) => m.id) : [LOOSE];
        for (const k of new Set(keys)) linked.set(k, [...(linked.get(k) ?? []), v]);
      }
      for (const [k, list] of linked) {
        if (k !== LOOSE && !blocks[k]) continue;
        rows.set(k, [
          ...(rows.get(k) ?? []),
          { key: k + "|" + doc.id, base: doc.id, versions: doc.versions, linked: list },
        ]);
      }
    }
    const order = [...rows.keys()]
      .filter((k) => k !== LOOSE)
      .sort((a, b) => {
        const x = blocks[a].date ?? "",
          y = blocks[b].date ?? "";
        if (!x !== !y) return x ? -1 : 1;
        return y.localeCompare(x) || a.localeCompare(b);
      });
    if (rows.has(LOOSE)) order.push(LOOSE);
    return order.map((k) => ({
      key: k,
      info: k === LOOSE ? null : blocks[k],
      rows: rows
        .get(k)!
        .sort(
          (a, b) =>
            b.linked[0].date.localeCompare(a.linked[0].date) ||
            b.base.localeCompare(a.base, "da", { numeric: true }),
        ),
    }));
  }, [data, blocks]);
  const entries = useMemo(
    () => feed.flatMap((g) => g.rows.map((row) => ({ group: g, row }))),
    [feed],
  );
  const pages = Math.max(1, Math.ceil(entries.length / PAGE));
  const current = Math.min(page, pages - 1);
  // The page's entries, regrouped under their meeting; a group split over pages is "fortsat".
  const shown: (FeedGroup & { continued: boolean })[] = [];
  for (const [i, e] of entries
    .slice(current * PAGE, current * PAGE + PAGE)
    .entries()) {
    const last = shown.at(-1);
    if (last?.key === e.group.key) last.rows.push(e.row);
    else
      shown.push({
        key: e.group.key,
        info: e.group.info,
        rows: [e.row],
        continued: i === 0 && e.group.rows[0] !== e.row,
      });
  }
  function reset<T>(set: (v: T) => void) {
    return (v: T) => {
      set(v);
      setPage(0);
    };
  }
  // Sized to the chosen option where the browser supports it, so the filters fit on one line.
  const field =
    "h-9 rounded-md border border-input bg-background px-3 text-[13px] [field-sizing:content] hover:bg-surface-hover";
  return (
    <div className="grid gap-x-10 gap-y-6 desk:grid-cols-[minmax(0,1fr)_280px]">
      <section aria-label="Dokumentoversigt" className="flex min-w-0 flex-col gap-6">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-faint" />
            <Input
              aria-label="Søg i dokumenter"
              placeholder="Søg i titel, nummer, afsender…"
              className="h-9 rounded-md border-input pl-9 text-[13px] md:text-[13px]"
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
                {k === "KOM" ? "Kommissionen" : k + " · " + seriesName(k)}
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
          <Toggle
            label="Kun nye"
            name="Kun nye"
            checked={onlyNew}
            onChange={reset(setOnlyNew)}
          />
          <Toggle
            label="Uden møde"
            name="Kun uden mødetilknytning"
            checked={onlyLoose}
            onChange={reset(setOnlyLoose)}
          />
        </div>
        <ol className="flex flex-col" aria-label="Dokumenter efter møde">
          {shown.map((g) => (
            <li
              key={g.key}
              className={spineRow}
              data-testid="feed-group"
              data-group={g.key}
            >
              <SpineDate
                today={today}
                date={g.info?.date ?? null}
                end={g.info?.endDate}
                upcoming={g.info?.timing === "upcoming_or_today"}
                empty={g.info ? "?" : "–"}
              />
              <SpineDot
                kind={
                  !g.info
                    ? "none"
                    : g.info.timing === "upcoming_or_today"
                      ? "upcoming"
                      : "held"
                }
              />
              <div className="flex min-w-0 flex-col gap-2.5 pb-7">
                <div className="flex flex-col gap-0.5">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <h3 className="text-[15px] font-semibold">
                      {g.info ? g.info.kind : "Uden mødetilknytning"}
                    </h3>
                    {g.info?.forum && (
                      <span className="text-[13px] text-ink-2">
                        {g.info.forum}
                      </span>
                    )}
                    {g.info?.date && g.info.date > today && (
                      <Mark>Kommende</Mark>
                    )}
                    {g.info && levels[g.info.confidence] && (
                      <span className="tag">{levels[g.info.confidence]}</span>
                    )}
                    {g.info?.cancelled && <span className="tag">Aflyst</span>}
                    {g.continued && (
                      <span className="text-xs text-faint">(fortsat)</span>
                    )}
                  </div>
                  {!g.info ? (
                    <span className="text-[13px] text-faint">
                      Dokumenter der ikke er knyttet til et møde
                    </span>
                  ) : (
                    g.info.agenda.length > 0 && (
                      <span
                        className="line-clamp-2 text-[13px] text-faint"
                        title={g.info.agenda.join("\n")}
                      >
                        {g.info.agenda.join(" · ")}
                      </span>
                    )
                  )}
                </div>
                <ul className="flex flex-col overflow-hidden rounded-lg border">
                  {g.rows.map((row) => (
                    <DocumentRow
                      key={row.key}
                      row={row}
                      d={described.get(row.base)!}
                      open={expanded.includes(row.key)}
                      onToggle={() =>
                        setExpanded((prev) =>
                          prev.includes(row.key)
                            ? prev.filter((k) => k !== row.key)
                            : [...prev, row.key],
                        )
                      }
                      onSelect={() => setSelected(row.base)}
                    />
                  ))}
                </ul>
              </div>
            </li>
          ))}
        </ol>
        {!data.length && (
          <p className="rounded-lg border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
            Ingen dokumenter matcher.
          </p>
        )}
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
      </section>
      <aside
        aria-label="Sagens nøgletal"
        className="order-first grid content-start gap-6 sm:grid-cols-2 desk:order-none desk:grid-cols-1"
      >
        {/* "Næste møde" sits directly in the box, so the box reads as one unit. */}
        <div className="grid grid-cols-[auto_minmax(0,1fr)] content-start gap-x-1 gap-y-1.5 rounded-xl bg-surface-next p-[18px] sm:col-span-2 desk:col-span-1">
          <span className="text-xs font-medium text-next-ink uppercase">
            Næste møde
          </span>
          <span className="text-xs font-medium text-next-ink uppercase">
            {next && "· " + relativeDay(next.date, today)}
          </span>
          {next ? (
            <>
              <span className="col-span-2 text-xl font-semibold">
                {shortDate(next.date)}
              </span>
              <span className="col-span-2 text-sm">
                {next.kind}
                {next.forum && " · " + next.forum}
              </span>
              <span className="col-span-2 text-[13px] text-ink-2">
                {totals.atNext === 1
                  ? "1 dokument tilknyttet"
                  : totals.atNext + " dokumenter tilknyttet"}
              </span>
            </>
          ) : (
            <>
              <span className="col-span-2 text-xl font-semibold">
                Intet planlagt
              </span>
              <span className="col-span-2 text-[13px] text-ink-2">
                Ingen bekræftede kommende møder
              </span>
            </>
          )}
        </div>
        <section className="flex flex-col gap-2" aria-labelledby="serier">
          <h2 id="serier" className="font-mono text-[11px] font-normal text-faint">
            DOKUMENTSERIER
          </h2>
          <ul>
            {present.map(([k]) => (
              <FilterRow
                key={k}
                pressed={series === k}
                count={totals.bySeries[k] ?? 0}
                onClick={() => reset(setSeries)(series === k ? "" : k)}
              >
                <SeriesChip
                  series={k === "KOM" ? "COM" : k}
                  inLink
                  className="px-1.5 py-px"
                />
                {seriesName(k)}
              </FilterRow>
            ))}
          </ul>
        </section>
        <section className="flex flex-col gap-2" aria-labelledby="tekst">
          <h2 id="tekst" className="font-mono text-[11px] font-normal text-faint">
            TEKST
          </h2>
          <ul>
            <FilterRow
              pressed={access === "open"}
              count={totals.published}
              onClick={() => reset(setAccess)(access === "open" ? "" : "open")}
            >
              Offentliggjort (DA/EN)
            </FilterRow>
            <FilterRow
              pressed={access === "closed"}
              count={totals.closed}
              onClick={() =>
                reset(setAccess)(access === "closed" ? "" : "closed")
              }
            >
              Ikke offentliggjort
            </FilterRow>
          </ul>
        </section>
      </aside>
      {selected && (
        <DocumentSheet
          key={selected}
          id={selected}
          onClose={() => setSelected(null)}
          summary={described.get(selected)}
        />
      )}
    </div>
  );
}

function DocumentRow({
  row,
  d,
  open,
  onToggle,
  onSelect,
}: {
  row: Row;
  d: ReturnType<typeof describe>;
  open: boolean;
  onToggle: () => void;
  onSelect: () => void;
}) {
  const v = row.linked[0];
  const suffix = versionNumber(row.base, v.label).slice(row.base.length);
  const isNew = row.versions.some((x) => x.isNew);
  const markings = [...new Set(row.linked.flatMap((x) => x.markings))];
  return (
    <>
      <li
        className="relative grid grid-cols-[40px_minmax(0,1fr)] items-center gap-x-3.5 gap-y-2 border-b border-line-row px-3.5 py-[11px] last:border-b-0 hover:bg-surface-hover sm:grid-cols-[40px_minmax(0,1fr)_auto]"
        data-testid="document-row"
        data-base={row.base}
        data-versions={row.versions.length}
      >
        <SeriesChip series={v.type} className="relative z-10 w-10" />
        <div className="flex min-w-0 flex-col gap-0.5">
          <span
            className="text-sm font-medium break-words"
            title={d.fullTitle || d.title}
          >
            {d.title}
          </span>
          <span className="flex flex-wrap items-center gap-x-1 text-xs text-faint">
            {/* The number opens the details; the whole row is its click target. */}
            <button
              type="button"
              className="font-mono text-faint outline-none after:absolute after:inset-0 after:content-[''] hover:text-foreground focus-visible:underline [&:focus-visible]:after:outline-2 [&:focus-visible]:after:outline-ring"
              onClick={onSelect}
            >
              {row.base}
            </button>
            {suffix && <span className="font-mono">{suffix.trim()}</span>}
            {d.topic && (
              <span title="Udledt af titel eller dokumenthoved">
                · {d.topic}
              </span>
            )}
            <span>· {docDate(v.date)}</span>
            {row.versions.length > 1 && (
              <span>
                ·{" "}
                <button
                  type="button"
                  aria-expanded={open}
                  aria-label={
                    (open ? "Skjul" : "Vis") + " versioner for " + row.base
                  }
                  className="relative z-10 inline-flex items-center gap-0.5 hover:text-foreground"
                  onClick={onToggle}
                >
                  {row.versions.length} versioner
                  <ChevronDown
                    className={cn("size-3.5 transition-transform", open && "rotate-180")}
                    aria-hidden="true"
                  />
                </button>
              </span>
            )}
            {(d.from || d.to) && (
              <span
                className="inline-flex items-center gap-1"
                title={
                  d.fromDerived
                    ? "Afsender udledt af titlen"
                    : "Fra dokumentets forside"
                }
              >
                · <Send className="size-3" aria-hidden="true" />
                {d.from ?? "?"}
                {d.to ? " → " + d.to : ""}
              </span>
            )}
          </span>
        </div>
        <div className="col-start-2 flex flex-wrap items-center gap-2 sm:col-start-auto sm:justify-end">
          {markings.length > 0 && (
            <span
              className="tag"
              data-testid="marking"
              title="Rådets distributionsmærkning. Siger ikke i sig selv, om dokumentet er offentligt."
            >
              {markings.join(", ")}
            </span>
          )}
          {isNew && <Mark>Ny</Mark>}
          <Availability versions={row.linked} />
        </div>
      </li>
      {open && (
        <li className="border-b border-line-row bg-surface-subtle last:border-b-0">
          <ul aria-label={"Versioner af " + row.base}>
            {row.versions.map((x) => (
              <li
                key={x.id}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3.5 py-2 pl-[68px] text-xs"
                data-testid="version-row"
                data-version={x.id}
              >
                <span className="font-mono">{x.id}</span>
                {x.markings.length > 0 && (
                  <span className="tag" title="Rådets distributionsmærkning">
                    {x.markings.join(", ")}
                  </span>
                )}
                {x.isNew && <Mark>Ny</Mark>}
                <span className="text-faint">{docDate(x.date)}</span>
                <MeetingChip versions={[x]} />
                <span className="ms-auto">
                  <Availability versions={[x]} compact />
                </span>
              </li>
            ))}
          </ul>
        </li>
      )}
    </>
  );
}


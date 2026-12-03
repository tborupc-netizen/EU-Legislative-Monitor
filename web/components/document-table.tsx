"use client";
import { useMemo, useState } from "react";
import {
  CalendarDays,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Copy,
  ExternalLink,
  EyeOff,
  Lock,
  Send,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { docDate, translateSubject } from "@/lib/document-labels";
import { relativeDay, shortDate } from "@/lib/format";
import {
  documentHandle,
  documentType,
  outlookSearch,
  isFileLabel,
  readableTitle,
  senderFromTitle,
  topicOf,
  versionNumber,
} from "@/lib/present";
import type { DocumentGroup, MeetingGroupInfo } from "@/lib/documents";
import { feedOf, type FeedGroup, type Row } from "@/lib/feed";
import { noticeTitle } from "@/lib/body-names";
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
const PAGE = 50;
/** The topic filter's value for documents without a derived topic. */
const NO_TOPIC = "\u0000";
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
  // A meeting notice names its body and file, followed by date, time and venue.
  const notice = noticeTitle(raw);
  const short = notice ?? readableTitle(raw);
  // Without any title the formatted number stands in; never the file name.
  const title =
    short ||
    (raw && !isFileLabel(raw) ? "Forslagets tekst" : "") ||
    subject ||
    group.id;
  const topic = notice
    ? "Mødeindkaldelse"
    : (topicOf(short) ?? topicOf(subject) ?? header?.kind ?? topicOf(raw));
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
  // With a Danish text the English one adds nothing to the list; it stays in the details.
  const languages = releases.some((r) => r.language === "da") ? ["da"] : ["en"];
  const byLanguage = languages.flatMap((lang) => {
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

/** A text the reader can open: an official DA/EN file, or a public copy in the Austrian EU database. */
const hasText = (v: Version) =>
  v.releases.length > 0 ||
  (v.access === "public" && Boolean(v.sourceFile || v.sourcePage));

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
  // Public according to the Austrian Parliament's EU database. An English copy links straight to
  // the PDF the database lists; the app only links to it and never fetches it.
  const english = versions.find((v) => v.access === "public" && v.sourceFile);
  if (english?.sourceFile)
    return (
      <a
        href={english.sourceFile}
        target="_blank"
        rel="noreferrer"
        aria-label={
          "Åbn PDF på engelsk – " +
          english.id +
          " – i Østrigs parlaments EU-database"
        }
        title="Offentlig ifølge Østrigs parlaments EU-database. Linket åbner den engelske PDF dér."
        className="relative z-10 inline-flex items-center gap-1 rounded-sm border border-published-line bg-published px-2 py-0.5 text-xs whitespace-nowrap text-fresh-ink hover:underline"
      >
        EN · AT
        <ExternalLink className="size-3" aria-hidden="true" />
      </a>
    );
  // A German copy only: link to the item page, where the file is shown.
  const austrian = versions.find((v) => v.access === "public" && v.sourcePage);
  if (austrian?.sourcePage)
    return (
      <a
        href={austrian.sourcePage}
        target="_blank"
        rel="noreferrer"
        aria-label={
          "Offentlig – åbn " + austrian.id + " i Østrigs parlaments EU-database"
        }
        title="Offentlig ifølge Østrigs parlaments EU-database. Linket åbner dokumentets side dér, hvor filen kan hentes."
        className="relative z-10 inline-flex items-center gap-1 rounded-sm border border-published-line bg-published px-2 py-0.5 text-xs whitespace-nowrap text-fresh-ink hover:underline"
      >
        Offentlig · AT
        <ExternalLink className="size-3" aria-hidden="true" />
      </a>
    );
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

export type NextMeetingSummary = {
  block: string | null;
  date: string;
  kind: string;
  forum: string;
} | null;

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

/** "3. nov." or "3. nov. – 12. nov. 2026" for the documents of a group without a meeting. */
function dateSpan([newest, oldest]: [string, string]) {
  if (!newest) return "uden dato";
  if (!oldest || oldest === newest) return "dateret " + shortDate(newest);
  return "dateret " + shortDate(oldest) + " – " + shortDate(newest);
}

const levels: Record<string, string> = {
  probable: "Sandsynlig behandling",
  possible: "Mulig behandling",
};

export function DocumentTable({
  groups,
  blocks,
  initialDocument,
  next,
  today,
}: {
  groups: DocumentGroup[];
  blocks: Record<string, MeetingGroupInfo>;
  initialDocument?: string;
  next: NextMeetingSummary;
  today: string;
}) {
  const [series, setSeries] = useState(""),
    [access, setAccess] = useState(""),
    [topic, setTopic] = useState<string | null>(null),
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
    const byTopic = new Map<string, number>();
    let published = 0;
    for (const g of groups) {
      const k = Object.keys(groupsOfSeries).find((s) =>
        groupsOfSeries[s].includes(g.versions[0].type),
      );
      if (k) bySeries[k] = (bySeries[k] ?? 0) + 1;
      if (g.versions.some(hasText)) published++;
      const t = described.get(g.id)?.topic ?? NO_TOPIC;
      byTopic.set(t, (byTopic.get(t) ?? 0) + 1);
    }
    // Most frequent topics first; documents without a topic last.
    const topics = [...byTopic].sort(
      ([a, x], [b, y]) =>
        Number(a === NO_TOPIC) - Number(b === NO_TOPIC) ||
        y - x ||
        a.localeCompare(b, "da"),
    );
    const atNext = next?.block
      ? groups.filter((g) =>
          g.versions.some((v) => v.meetings.some((m) => m.id === next.block)),
        ).length
      : 0;
    return {
      bySeries,
      topics,
      published,
      closed: groups.length - published,
      atNext,
    };
  }, [groups, described, next]);
  // Filters work per base document, as in the earlier table; the count is of base documents.
  const data = useMemo(() => {
    const allowed = series ? groupsOfSeries[series] : null;
    return groups.flatMap((group) => {
      const versions = group.versions;
      const published = versions.some(hasText);
      if (allowed && !allowed.includes(versions[0].type)) return [];
      if (access === "open" && !published) return [];
      if (access === "closed" && published) return [];
      if (
        topic !== null &&
        (described.get(group.id)?.topic ?? NO_TOPIC) !== topic
      )
        return [];
      return [{ id: group.id, versions }];
    });
  }, [groups, described, series, access, topic]);
  const feed = useMemo(() => feedOf(data, blocks), [data, blocks]);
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
        range: e.group.range,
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
  return (
    <div className="grid gap-x-10 gap-y-6 desk:grid-cols-[minmax(0,1fr)_280px]">
      <section aria-label="Dokumentoversigt" className="flex min-w-0 flex-col gap-6">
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
                date={g.info ? g.info.date : (g.range?.[0] ?? null)}
                end={g.info?.endDate}
                upcoming={g.info?.timing === "upcoming_or_today"}
                muted={!g.info}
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
                      Ikke knyttet til et møde
                      {g.range && " · " + dateSpan(g.range)}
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
            {groups.length ? "Ingen dokumenter matcher." : "Ingen dokumenter endnu."}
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
              Offentliggjort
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
        {totals.topics.length > 0 && (
          <section className="flex flex-col gap-2" aria-labelledby="emner">
            <h2
              id="emner"
              className="font-mono text-[11px] font-normal text-faint"
              title="Emnet er udledt af titel, kildens emnemærkning eller dokumenthoved"
            >
              EMNE
            </h2>
            <ul>
              {totals.topics.map(([t, n]) => (
                <FilterRow
                  key={t}
                  pressed={topic === t}
                  count={n}
                  onClick={() => reset(setTopic)(topic === t ? null : t)}
                >
                  {t === NO_TOPIC ? (
                    <span className="text-muted-foreground">Uden emne</span>
                  ) : (
                    t
                  )}
                </FilterRow>
              ))}
            </ul>
          </section>
        )}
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

/** Copies an Outlook search for the document ("st12969", "wk1496") to paste into Outlook's search. */
function CopyHandle({ base }: { base: string }) {
  const [copied, setCopied] = useState(false);
  const handle = documentHandle(base);
  const search = outlookSearch(base);
  async function copy() {
    try {
      await navigator.clipboard.writeText(search);
    } catch {
      // Without the clipboard API (an insecure context), the selection route still works.
      const field = document.createElement("textarea");
      field.value = search;
      document.body.append(field);
      field.select();
      document.execCommand("copy");
      field.remove();
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }
  const Icon = copied ? Check : Copy;
  return (
    <button
      type="button"
      onClick={copy}
      aria-label={"Kopiér Outlook-søgning efter " + handle}
      title={copied ? "Kopieret: " + search : "Kopiér Outlook-søgning: " + search}
      className={cn(
        "relative z-10 inline-grid size-7 place-items-center rounded-md border border-input bg-background text-ink-2 hover:border-brand hover:bg-brand-tint hover:text-brand",
        copied && "border-brand bg-brand-tint text-brand",
      )}
    >
      <Icon className="size-4" aria-hidden="true" />
      <span className="sr-only" aria-live="polite">
        {copied ? "Kopieret" : ""}
      </span>
    </button>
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
  // The topic leads the title, unless the title already starts with it ("Dagsorden", "Forslagets tekst").
  const lead =
    d.topic &&
    !d.title.toLocaleLowerCase("da").startsWith(d.topic.toLocaleLowerCase("da"))
      ? d.topic
      : null;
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
          <span className="text-sm break-words" title={d.fullTitle || d.title}>
            {lead && (
              <strong
                className="font-semibold"
                title="Emne udledt af titel eller dokumenthoved"
              >
                {lead}:{" "}
              </strong>
            )}
            <span className={lead ? undefined : "font-medium"}>{d.title}</span>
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
          <Availability versions={row.linked} />
          <CopyHandle base={row.base} />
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


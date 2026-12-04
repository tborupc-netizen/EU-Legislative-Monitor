export const names: Record<string, string> = {
  "2021/0106(COD)": "AI-forordningen",
  "2023/0156(COD)": "EU’s toldreform",
  "2026/0265(COD)": "Udbudsforordningen",
};
export function caseName(id: string | null, title?: string | null) {
  return names[id ?? ""] || title || id || "Uden titel";
}
/** The longest populærtitel; the database enforces the same limit (monitor.case_label). */
export const LABEL_MAX = 22;
/**
 * The populærtitel as stored: trimmed and with whitespace collapsed. Empty gives null; a longer
 * name gives undefined (invalid), so the caller can refuse it rather than cut it.
 */
export function cleanLabel(value: unknown): string | null | undefined {
  const text = String(value ?? "")
    .replace(/\s+/g, " ")
    .trim();
  if (!text) return null;
  return [...text].length <= LABEL_MAX ? text : undefined;
}
/** The user's own short name for a followed case (sidebar, lists); else the usual name. */
export function caseLabel(
  id: string | null,
  c: { label?: string | null; short_title?: string | null },
) {
  return c.label || caseName(id, c.short_title);
}
/**
 * The heading of the case page: the short Danish title of the proposal's status sheet on eu.dk,
 * from Folketingets åbne data (details.ft_title); else the name from EU Law Tracker/CELLAR.
 */
export function caseTitle(
  id: string | null,
  c: { details?: unknown; short_title?: string | null; title?: string | null },
) {
  const ft = (c.details as { ft_title?: unknown } | null)?.ft_title;
  return (
    (typeof ft === "string" && ft.trim()) ||
    caseName(id, c.short_title || c.title)
  );
}
export const START_CASE = "startsag";
export const caseUrl = (id: string, tab = "dokumenter") =>
  "/sag/" + encodeURIComponent(id) + "?fane=" + tab;
export function date(value?: string | null, time = false) {
  return value
    ? new Intl.DateTimeFormat("da-DK", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "Europe/Copenhagen",
        ...(time ? { hour: "2-digit", minute: "2-digit" } : {}),
      }).format(new Date(value))
    : "Ikke registreret";
}
export function status(details: unknown) {
  const raw = String(
    (details as { cellar_status?: string } | null)?.cellar_status ?? "",
  )
    .split("/")
    .pop();
  return raw === "PROP_ADOPTED"
    ? "Vedtaget"
    : raw === "PROP_PENDING"
      ? "Under behandling"
      : raw || "Status uafklaret";
}
export const disclosures: Record<string, string> = {
  public: "Offentlig",
  partial: "Delvist offentlig",
  not_public: "Ikke offentlig",
  unknown: "Uafklaret",
};
export type Params = Record<string, string | undefined>;
export function cleanParams(
  v: Record<string, string | string[] | undefined>,
): Params {
  return Object.fromEntries(
    Object.entries(v).map(([k, x]) => [k, Array.isArray(x) ? x[0] : x]),
  );
}
export function rows<T>(response: { data: T[] | null; error: unknown }): T[] {
  if (response.error) throw Error("Databaseopslag mislykkedes");
  return response.data ?? [];
}
/** Start of the "new" window: documents and versions first seen in the last 14 days. */
export function recentSince(days = 14) {
  return new Date(Date.now() - days * 86400000).toISOString();
}

const COPENHAGEN = "Europe/Copenhagen";
/** Today's calendar date in Copenhagen as ISO "YYYY-MM-DD". */
export function todayIso(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: COPENHAGEN }).format(now);
}
/** A calendar date ("2026-12-03"), read at noon UTC so no time zone moves it to another day. */
function calendar(iso: string) {
  return new Date(iso.slice(0, 10) + "T12:00:00Z");
}
/** "3. dec. 2026"; without the year ("3. dec.") when `year` is false. */
export function shortDate(iso: string | null | undefined, year = true) {
  if (!iso) return "Dato uafklaret";
  return new Intl.DateTimeFormat("da-DK", {
    day: "numeric",
    month: "short",
    ...(year ? { year: "numeric" } : {}),
    timeZone: "UTC",
  }).format(calendar(iso));
}
/** Day and month apart, for date columns: { day: "3", month: "dec." }. */
export function dayMonth(iso: string) {
  const d = calendar(iso);
  const part = (o: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("da-DK", { ...o, timeZone: "UTC" }).format(d);
  return {
    day: part({ day: "numeric" }).replace(".", ""),
    month: part({ month: "short" }),
    year: d.getUTCFullYear(),
  };
}
/** "1. dec. 2026, 12.28" in Copenhagen time. */
export function dateTime(value: string | null | undefined) {
  if (!value) return "Ikke registreret";
  const d = new Date(value);
  const day = new Intl.DateTimeFormat("da-DK", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: COPENHAGEN,
  }).format(d);
  const time = new Intl.DateTimeFormat("da-DK", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: COPENHAGEN,
  }).format(d);
  return day + ", " + time.replace(":", ".");
}
/** Days from today to a calendar date, in words: "I DAG", "I MORGEN", "OM 6 DAGE". */
export function relativeDay(iso: string, today = todayIso()) {
  const days = Math.round(
    (calendar(iso).getTime() - calendar(today).getTime()) / 86400000,
  );
  if (days <= 0) return "I DAG";
  if (days === 1) return "I MORGEN";
  return "OM " + days + " DAGE";
}

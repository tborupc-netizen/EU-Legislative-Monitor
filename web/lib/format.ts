export const names: Record<string, string> = {
  "2021/0106(COD)": "AI-forordningen",
  "2023/0156(COD)": "EU’s toldreform",
  "2026/0265(COD)": "Udbudsforordningen",
};
export function caseName(id: string | null, title?: string | null) {
  return names[id ?? ""] || title || id || "Uden titel";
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

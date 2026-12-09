export const accessLabels: Record<string, string> = {
  public: "Offentlig",
  partial: "Delvist offentlig",
  not_public: "Ikke offentlig",
  unknown: "Uafklaret",
};
export const seriesLabels: Record<string, string> = {
  ST: "Rådets standarddokument",
  WK: "Arbejdsdokument i Rådet",
  CM: "Meddelelse fra Rådets Generalsekretariat",
  COM: "Dokument fra Europa-Kommissionen",
  SWD: "Arbejdsdokument fra Kommissionens tjenestegrene",
  SEC: "Dokument fra Kommissionens Generalsekretariat",
  PE: "Dokument i Europa-Parlamentets dokumentserie",
};
/** Status of a file's document header (its first page, at most 4,000 characters). */
export const indexLabels: Record<string, string> = {
  indexed: "Dokumenthoved læst",
  pending: "Afventer dokumenthoved",
  partial_text: "Dokumenthoved læst",
  no_text: "Ingen udtrækkelig tekst på første side",
  not_needed: "Ikke hentet: den engelske udgave giver dokumenthovedet",
  download_error: "Downloadfejl",
  extract_error: "Tekstudtræk fejlede",
  no_verified_release: "Ingen verificeret fil",
};
export function sourceLink(value: string | null | undefined) {
  if (!value) return null;
  try {
    const u = new URL(value);
    return /^https?:$/.test(u.protocol) &&
      !u.username &&
      !u.password &&
      (u.hostname === "europa.eu" || u.hostname.endsWith(".europa.eu"))
      ? u.href
      : null;
  } catch {
    return null;
  }
}
/** Source evidence pages: official EU hosts and the Austrian Parliament's EU database items.
 * Only for evidence lists, never for file links. */
export function evidenceLink(value: string | null | undefined) {
  const official = sourceLink(value);
  if (official || !value) return official;
  try {
    const u = new URL(value);
    return u.protocol === "https:" &&
      !u.username &&
      !u.password &&
      !u.search &&
      u.hostname === "www.parlament.gv.at" &&
      /^\/gegenstand\/[A-Z]+\/EU\/\d+$/.test(u.pathname)
      ? u.href
      : null;
  } catch {
    return null;
  }
}
/**
 * The address of a public English or multilingual PDF in the Austrian Parliament's EU database, as its
 * item page lists it (https://www.parlament.gv.at/dokument/XXVIII/EU/105993/imfname_11708943.pdf). Only
 * linked, never fetched; any other host, path, query or file type gives null.
 */
export function austrianFileLink(value: string | null | undefined) {
  if (!value) return null;
  try {
    const u = new URL(value);
    return u.protocol === "https:" &&
      !u.username &&
      !u.password &&
      !u.search &&
      !u.hash &&
      u.hostname === "www.parlament.gv.at" &&
      /^\/dokument\/[A-Z]+\/EU\/\d+\/[A-Za-z0-9_.-]+\.pdf$/.test(u.pathname)
      ? u.href
      : null;
  } catch {
    return null;
  }
}
/** A public PDF in the Austrian EU database: an English copy, or one in several languages ("mul"). */
export type AustrianFile = { url: string; language: "en" | "mul" };

/**
 * The PDF to link for each version, from rows of monitor_source_files: the English copy before a
 * multilingual one, and among several the first row. Every address is validated again; any other
 * language gives nothing (a German copy keeps the link to its item page).
 */
export function austrianFiles(
  rows: {
    version_id: string | null;
    language: string | null;
    url: string | null;
  }[],
) {
  const files = new Map<string, AustrianFile>();
  for (const r of rows) {
    const language =
      r.language === "en" || r.language === "mul" ? r.language : null;
    const url = language ? austrianFileLink(r.url) : null;
    if (!r.version_id || !language || !url) continue;
    const known = files.get(r.version_id);
    if (!known || (known.language === "mul" && language === "en"))
      files.set(r.version_id, { url, language });
  }
  return files;
}

/** The chip, accessible name and tooltip of a direct link to a PDF in the Austrian EU database. */
export function austrianFileLabel(file: AustrianFile, id: string) {
  const source = "Offentlig ifølge Østrigs parlaments EU-database. ";
  return file.language === "en"
    ? {
        chip: "EN · AT",
        aria:
          "Åbn PDF på engelsk – " + id + " – i Østrigs parlaments EU-database",
        title: source + "Linket åbner den engelske PDF dér.",
      }
    : {
        chip: "PDF · AT",
        aria:
          "Åbn flersproget PDF – " + id + " – i Østrigs parlaments EU-database",
        title:
          source +
          "Linket åbner PDF'en dér. Databasen angiver filen som flersproget.",
      };
}

/**
 * The address of a Commission proposal's status sheet on eu.dk, as the collector derives it from
 * Folketingets åbne data (https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/index.htm).
 * Only linked, never fetched; any other host, path, query or form gives null.
 */
export function euDkStatusLink(value: string | null | undefined) {
  if (!value) return null;
  try {
    const u = new URL(value);
    return u.protocol === "https:" &&
      !u.username &&
      !u.password &&
      !u.search &&
      !u.hash &&
      u.hostname === "www.eu.dk" &&
      /^\/samling\/\d{4}[12]\/kommissionsforslag\/kom\(\d{4}\)\d{4}\/index\.htm$/.test(
        u.pathname,
      )
      ? u.href
      : null;
  } catch {
    return null;
  }
}
export function docDate(value: string | null | undefined, withTime = false) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("da-DK", {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(withTime ? ({ hour: "2-digit", minute: "2-digit" } as const) : {}),
    timeZone: "Europe/Copenhagen",
  }).format(new Date(value));
}

/** Official subject labels from a source's document link, e.g. EU Law Tracker. */
const subjects: Record<string, string> = {
  "provisional agenda": "Foreløbig dagsorden",
  agenda: "Dagsorden",
  "draft agenda": "Udkast til dagsorden",
  "outcome of proceedings": "Resultat af drøftelserne",
  "presidency compromise text": "Formandskabets kompromistekst",
  "mandate for negotiations with the european parliament":
    "Mandat til forhandlinger med Europa-Parlamentet",
  "general approach": "Generel indstilling",
  note: "Notat",
  "i/a item note": "I/A-punktsnotat",
  "i item note": "I-punktsnotat",
  "proposal for an act": "Forslag til retsakt",
  "proposal for a regulation": "Forslag til forordning",
  "legislative acts": "Lovgivningsmæssige retsakter",
  "impact assessment": "Konsekvensanalyse",
  "summary of impact assessment": "Resumé af konsekvensanalyse",
  "opinion on impact assessment": "Udtalelse om konsekvensanalyse",
};

/** The source's subject label in Danish, e.g. "Provisional agenda" -> "Foreløbig dagsorden". */
export function translateSubject(subject: string | null | undefined) {
  const key = subject
    ?.trim()
    .toLowerCase()
    .replace(/[‘’'"]/g, "");
  return key ? (subjects[key] ?? subject!.trim()) : null;
}

/** A title that is only the document code, as in EU Law Tracker's "CM_2096_2025_INIT (…)". */
const codeLabel = /^[A-Z]{2,4}([_/ -]+[A-Z0-9]+){2,}\s*(\(|$)/;
/** Titles that only name a body or a document form, as many agendas and notes do. */
const generic =
  /^(working party|attach|att\.|wp |permanent representatives committee|de faste repr|coreper|council|rådet|arbejdsgruppe|preparation of|note|cover note|i\/a item note|outcome of proceedings|provisional agenda)/i;

export function describeTitle(title: string, subject: string | null) {
  const key = subject
    ?.trim()
    .toLowerCase()
    .replace(/[‘’'"]/g, "");
  const label = key ? (subjects[key] ?? subject!.trim()) : null;
  const isGeneric =
    !title ||
    codeLabel.test(title.trim()) ||
    (generic.test(title.trim()) && title.length < 110);
  return {
    title: title || "Titel ikke oplyst i kilden",
    subject: isGeneric && label ? label : null,
  };
}

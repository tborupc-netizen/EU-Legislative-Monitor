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
export const indexLabels: Record<string, string> = {
  indexed: "Indekseret",
  pending: "Afventer indeksering",
  partial_text: "Nogle sider uden tekst",
  no_text: "Ingen udtrækkelig tekst",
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
export function docDate(value: string | null | undefined, withTime = false) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("da-DK", {
    day: "2-digit",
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
};

/** Titles that only name a body or a document form, as many agendas and notes do. */
const generic =
  /^(working party|attach|att\.|wp |permanent representatives committee|de faste repr|coreper|council|rådet|arbejdsgruppe|preparation of|note|cover note|i\/a item note|outcome of proceedings|provisional agenda)/i;

export function describeTitle(title: string, subject: string | null) {
  const label = subject
    ? (subjects[subject.trim().toLowerCase()] ?? subject.trim())
    : null;
  const isGeneric =
    !title || (generic.test(title.trim()) && title.length < 110);
  return {
    title: title || "Titel ikke oplyst i kilden",
    subject: isGeneric && label ? label : null,
  };
}

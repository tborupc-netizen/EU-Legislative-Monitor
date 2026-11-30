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

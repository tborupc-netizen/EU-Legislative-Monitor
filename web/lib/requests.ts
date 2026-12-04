/** Danish labels shared by the request queue, settings and dashboard. */
export const requestStatus: Record<string, string> = {
  pending: "Afventer behandling",
  identifying: "Identifikation i gang",
  collecting: "Dataindsamling i gang",
  ready: "Klar",
  partial: "Delvist indsamlet",
  unidentified: "Kunne ikke identificeres",
  failed: "Teknisk fejl",
  cancelled: "Annulleret",
};

/** Progress steps. A final problem is shown on the step where it happened. */
export const requestSteps = [
  "Modtaget",
  "Identifikation",
  "Dataindsamling",
  "Klar",
] as const;

export function requestStep(status: string | null) {
  switch (status) {
    case "identifying":
    case "unidentified":
      return 1;
    case "collecting":
    case "failed":
      return 2;
    case "ready":
    case "partial":
      return 3;
    default:
      return 0;
  }
}

export const openRequest = (status: string | null) =>
  ["pending", "identifying", "collecting", "failed", "unidentified"].includes(
    status ?? "",
  );
export const canCancel = (status: string | null) =>
  ["pending", "failed", "unidentified"].includes(status ?? "");
export const canRetry = (status: string | null) =>
  ["failed", "unidentified", "cancelled"].includes(status ?? "");

export const eventCategories: Record<string, string> = {
  documents: "Nye grunddokumenter",
  versions: "Nye revisioner, tillæg og rettelser",
  languages: "Nye offentlige sprogudgaver",
  access: "Ændret offentlighedsstatus",
  meetings: "Mødeopdateringer: nye, flyttede og aflyste møder",
  agenda: "Nye bekræftede dagsordenspunkter",
  relations: "Nye dokumentrelationer",
};

export const notificationStatus: Record<string, string> = {
  pending: "Klar til afsendelse",
  sending: "Afsendes",
  sent: "Sendt",
  ambiguous: "Afsendelse uafklaret",
  failed: "Kunne ikke sendes",
  dry_run: "Prøvekørsel – ikke sendt",
};

export const runStatus: Record<string, string> = {
  running: "Kører",
  succeeded: "Gennemført",
  partial: "Delvist gennemført",
  failed: "Fejlede",
  interrupted: "Afbrudt",
};

/** Known structural limits of the sources. Shown with the latest run status. */
export const structuralLimits = [
  "Rådets dokumentregister er den primære kilde, men registerintegrationen er deaktiveret. Rådets robots.txt tillader ikke automatisk hentning, og registeret besvarer automatiske forespørgsler med en browserkontrol. Ikke-offentlige dokumenter kendes kun, når en anden kilde nævner dem.",
  "Rådets dokument-RSS viser de seneste 500 poster. Kortlivede poster mellem to kørsler kan overses. Manglende overlap markeres som et muligt dækningshul.",
  "Mødekalender og dagsordener kan ændres. Et møde vises som bekræftet behandling, kun når en kilde knytter sagen til mødet.",
  "Fra offentliggjorte danske og engelske PDF-udgaver læses kun dokumenthovedet (første side, højst 4.000 tegn), i begrænsede daglige batches og uden OCR. Den danske udgave hentes kun, når den engelske ikke giver et dokumenthoved. Enkelte CELLAR-filer svarer med HTTP 406.",
  "Historisk dækning før 2025 er ufuldstændig for nogle arbejdsgrupper.",
];

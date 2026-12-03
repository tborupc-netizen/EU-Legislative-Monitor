/**
 * Council body names in English for display. A pure module without imports, so tests run in plain
 * Node (tests/web/). Only the displayed name changes: the source registrations keep the names as
 * collected, and an unknown German name is shown as it is rather than guessed.
 */

/** The Council's configurations by their German names in the Austrian Parliament's EU database. */
const germanCouncils: [RegExp, string][] = [
  [/allgemeine angelegenheiten/, "General Affairs Council"],
  [/auswärtige angelegenheiten/, "Foreign Affairs Council"],
  [/wirtschaft und finanzen|ecofin/, "Economic and Financial Affairs Council"],
  [/justiz und inneres/, "Justice and Home Affairs Council"],
  [
    /beschäftigung|sozialpolitik/,
    "Employment, Social Policy, Health and Consumer Affairs Council",
  ],
  [
    /wettbewerbsfähigkeit/,
    "Competitiveness Council (Internal Market, Industry, Research and Space)",
  ],
  [
    /verkehr|telekommunikation|energie/,
    "Transport, Telecommunications and Energy Council",
  ],
  [/landwirtschaft|fischerei/, "Agriculture and Fisheries Council"],
  [/umwelt/, "Environment Council"],
  [/bildung|jugend|kultur/, "Education, Youth, Culture and Sport Council"],
];

/**
 * Words of German working party names, as the Council names the same working parties in English.
 * A name is translated only when every part of it is known.
 */
const germanTerms: Record<string, string> = {
  "wettbewerbsfähigkeit und wachstum": "Competitiveness and Growth",
  binnenmarkt: "Internal Market",
  industrie: "Industry",
  "öffentliches auftragswesen": "Public Procurement",
  zollunion: "Customs Union",
  gesellschaftsrecht: "Company Law",
  "geistiges eigentum": "Intellectual Property",
  patente: "Patents",
  "technische harmonisierung": "Technical Harmonisation",
  kraftfahrzeuge: "Motor Vehicles",
  energie: "Energy",
  umwelt: "Environment",
  steuerfragen: "Tax Questions",
  "direkte steuern": "Direct Taxation",
  "indirekte steuern": "Indirect Taxation",
  finanzdienstleistungen: "Financial Services",
  bankenunion: "Banking Union",
  sozialfragen: "Social Questions",
  landverkehr: "Land Transport",
  seeverkehr: "Shipping",
  luftverkehr: "Aviation",
  "telekommunikation und informationsgesellschaft":
    "Telecommunications and Information Society",
  forschung: "Research",
  raumfahrt: "Space",
  "bessere rechtsetzung": "Better Regulation",
  zivilrecht: "Civil Law",
  datenschutz: "Data Protection",
  gesundheitswesen: "Public Health",
  "arzneimittel und medizinprodukte": "Pharmaceuticals and Medical Devices",
  verbraucherschutz: "Consumer Protection",
  "verbraucherschutz und -information": "Consumer Protection and Information",
  wettbewerb: "Competition",
  handelsfragen: "Trade Questions",
  "staatliche beihilfen": "State Aid",
  "digitale fragen": "Digital Questions",
  "statistik": "Statistics",
};

const GERMAN = /^(rat\b|ausschuss\b|(ad-hoc-)?(arbeits)?gruppe\b)|[äöüß]/i;

/** Whether a body name is German (from the Austrian EU database). */
export function isGermanBody(name: string) {
  return GERMAN.test(name.trim());
}

/** "Wettbewerbsfähigkeit und Wachstum (Öffentliches Auftragswesen)" in English, or null. */
function translateTerm(term: string): string | null {
  const t = term.replace(/\s+/g, " ").trim();
  const inner = t.match(/^(.*?)\s*\((.+)\)$/);
  if (inner) {
    const head = translateTerm(inner[1]);
    const sub = translateTerm(inner[2]);
    return head && sub ? head + " (" + sub + ")" : null;
  }
  const key = t.toLocaleLowerCase("de");
  if (germanTerms[key]) return germanTerms[key];
  const parts = key.split(/\s*,\s*|\s+und\s+/);
  if (parts.length < 2) return null;
  const words = parts.map((p) => germanTerms[p] ?? null);
  if (words.some((w) => !w)) return null;
  return words.slice(0, -1).join(", ") + " and " + words.at(-1);
}

/** Small words that stay in lower case in a title-cased name. */
const SMALL = new Set([
  "a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with",
]);
/** Abbreviations that stay in capitals. */
const ACRONYMS = new Set([
  "EU", "EEA", "ECB", "EIB", "AI", "SME", "SMES", "ICT", "UN", "WTO", "OECD", "ESA", "EFTA",
  "COREPER", "JHA", "CFSP", "CSDP", "TTE", "EPSCO", "ECOFIN", "COMPET", "AGRIFISH", "EYCS",
]);

/**
 * Runs of words in capitals in normal title case: "ATT. WORKING PARTY ON COMPETITIVENESS AND GROWTH
 * (Internal Market)" -> "Att. Working Party on Competitiveness and Growth (Internal Market)".
 * Words that are already in mixed case and known abbreviations are kept.
 */
export function capitalsToTitle(text: string) {
  return text.replace(
    /[A-ZÆØÅÄÖÜ][A-ZÆØÅÄÖÜ0-9'’.&-]*(?:\s+[A-ZÆØÅÄÖÜ0-9][A-ZÆØÅÄÖÜ0-9'’.&-]*)*/g,
    (run) => {
      const words = run.split(/\s+/);
      // A single short word ("EU", "COM") is an abbreviation, not a word in capitals.
      if (words.length < 2 && run.length < 5) return run;
      return words
        .map((w, i) => {
          if (ACRONYMS.has(w.replace(/[^A-Z0-9]/g, ""))) return w;
          const lower = w.toLowerCase();
          if (i > 0 && SMALL.has(lower)) return lower;
          return lower.charAt(0).toUpperCase() + lower.slice(1);
        })
        .join(" ");
    },
  );
}

/**
 * An English body name as the Council writes it in an agenda title, in a readable form:
 * "ATT. WORKING PARTY ON COMPETITIVENESS AND GROWTH (Internal Market) - AFFORDABLE HOUSING ACT"
 * -> base "Working Party on Competitiveness and Growth (Internal Market)", attachés, tail
 * "Affordable Housing Act". The date, time and venue of a meeting notice are dropped.
 */
export function englishBodyParts(name: string) {
  let t = name
    .replace(/\s+/g, " ")
    .replace(/\s+Date:.*$/i, "")
    .trim();
  const attaches = /^(att\.?|attach[ée]s)\s+/i.test(t);
  t = t.replace(/^(att\.?|attach[ée]s)\s+/i, "");
  t = capitalsToTitle(t);
  const split = t.match(/^(.+?)\s+[-–—]\s+(.+)$/);
  return {
    base: split ? split[1] : t,
    attaches,
    tail: split ? split[2] : null,
  };
}

/** The readable English name: "Working Party on … (Internal Market) (attachés) – Affordable Housing Act". */
export function readableEnglishBody(name: string) {
  const { base, attaches, tail } = englishBodyParts(name);
  return base + (attaches ? " (attachés)" : "") + (tail ? " – " + tail : "");
}

/**
 * A body's name in English. The Austrian Parliament's EU database names Council bodies in German
 * ("Rat \"Wettbewerbsfähigkeit (…)\"", "Ausschuss der Ständigen Vertreter (AStV) - 1. Teil",
 * "Gruppe \"Wettbewerbsfähigkeit und Wachstum\" – Binnenmarkt"); a group can name several bodies
 * separated by commas. `known` is an English name of the same body from another source (an agenda
 * of the same working party), preferred over a translation.
 */
export function englishBodyName(name: string, known?: string | null): string {
  const n = name.replace(/\s+/g, " ").trim();
  if (!isGermanBody(n)) return readableEnglishBody(n);
  if (known) return known;
  // Several bodies in one group: "Rat \"…\", Ausschuss der Ständigen Vertreter (AStV) - 1. Teil".
  const bodies = n.split(
    /,\s+(?=(?:rat|ausschuss|(?:ad-hoc-)?(?:arbeits)?gruppe)\b)/i,
  );
  if (bodies.length > 1) return bodies.map((b) => englishBodyName(b)).join(" / ");
  const lower = n.toLocaleLowerCase("de");
  if (/ständigen vertreter|\bastv\b/.test(lower)) {
    if (/\b2\.\s*teil\b|\bteil 2\b/.test(lower)) return "Coreper II";
    if (/\b1\.\s*teil\b|\bteil 1\b/.test(lower)) return "Coreper I";
    return "Coreper";
  }
  if (/^rat\b/.test(lower)) {
    for (const [pattern, english] of germanCouncils)
      if (pattern.test(lower)) return english;
    return lower === "rat" ? "Council" : n;
  }
  // Gruppe "Zollunion", Gruppe "Wettbewerbsfähigkeit und Wachstum" – Binnenmarkt,
  // Gruppe "Wettbewerbsfähigkeit und Wachstum (Öffentliches Auftragswesen)".
  const party = n.match(
    /^(?:ad-hoc-)?(?:arbeits)?gruppe\s*[„"“]([^"”“]+)[”"“]\s*(?:[-–—]\s*(.+))?$/i,
  );
  if (party) {
    const head = translateTerm(party[1]);
    const sub = party[2] ? translateTerm(party[2]) : null;
    if (head && (!party[2] || sub))
      return "Working Party on " + head + (sub ? " (" + sub + ")" : "");
  }
  return n;
}

/** The working party code of an Austrian EU database registration: "at:WWBIN:2026-12-02" -> "WWBIN". */
export function austrianCode(meetingId: string) {
  return meetingId.match(/^at:([^:]+):/)?.[1] ?? null;
}

/**
 * English names of working parties by their Austrian code, learned from the case's agenda
 * registrations: an Austrian agenda (CM) names its body in English ("ATT. WORKING PARTY ON
 * COMPETITIVENESS AND GROWTH (Internal Market) - …"), other documents of the same session only by
 * the German group. Only the working party itself is kept, not the file or the attachés format.
 */
export function englishNamesByCode(
  registrations: { meeting_id: string; body: string | null }[],
) {
  const names = new Map<string, string>();
  for (const r of registrations) {
    const code = austrianCode(r.meeting_id);
    if (!code || !r.body || isGermanBody(r.body) || names.has(code)) continue;
    names.set(code, englishBodyParts(r.body).base);
  }
  return names;
}

/**
 * The title of a Council meeting notice (CM): "ATT. WORKING PARTY ON … - AFFORDABLE HOUSING ACT
 * Date: 2 December 2026 Time: 10:00 Venue: …" names the body and the file; date, time and venue are
 * dropped. Null for any other title.
 */
export function noticeTitle(title: string) {
  return /\sDate:\s*\d/.test(title) ? readableEnglishBody(title) : null;
}

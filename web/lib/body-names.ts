/**
 * Council body names in English for display. A pure module without imports, so tests run in plain
 * Node (tests/web/).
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
/** German working party names seen in the Austrian EU database, in the Council's English. */
const germanParties: [RegExp, string][] = [
  [/^zollunion$/, "Customs Union"],
  [
    /^wettbewerbsfähigkeit und wachstum \(öffentliches auftragswesen\)$/,
    "Competitiveness and Growth (Public Procurement)",
  ],
  [/^öffentliches auftragswesen$/, "Public Procurement"],
  [/^wettbewerbsfähigkeit und wachstum$/, "Competitiveness and Growth"],
];

/**
 * A body's name in English. The Austrian Parliament's EU database names Council bodies in German
 * ("Rat \"Wettbewerbsfähigkeit (…)\"", "Ausschuss der Ständigen Vertreter (AStV) - 1. Teil"). Only
 * the displayed name changes; the source registrations keep the name as collected. An unknown
 * German name is shown as it is rather than guessed.
 */
export function englishBodyName(name: string): string {
  const n = name.replace(/\s+/g, " ").trim();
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
  const party = lower.match(/^(?:ad-hoc-)?(?:arbeits)?gruppe\s*[„"“]?([^"”“]+)[”"“]?$/);
  if (party) {
    for (const [pattern, english] of germanParties)
      if (pattern.test(party[1].trim())) return "Working Party on " + english;
    return n;
  }
  return n;
}

/**
 * Pure presentation helpers: document types, a short meaningful title, the derived topic, sender and
 * recipient. Nothing here changes source data. Derived values are marked as derived in the UI.
 */

export type Tone =
  "blue" | "amber" | "teal" | "violet" | "rose" | "slate" | "green";

export const documentTypes: Record<
  string,
  { short: string; label: string; description?: string; tone: Tone }
> = {
  ST: {
    short: "Rådsdokument",
    label: "Rådsdokument (ST) · Standard Document",
    description:
      "Lovforslag, kompromistekster, rådspositioner, beslutninger og konklusioner",
    tone: "blue",
  },
  WK: {
    short: "Arbejdsdokument",
    label: "Arbejdsdokument (WK) · Working Document",
    description:
      "Arbejdspapirer, tekniske notater, medlemsstatskommentarer og uformelle kompromisforslag",
    tone: "amber",
  },
  CM: {
    short: "Mødedokument",
    label: "Mødedokument (CM) · Communication",
    description:
      "Mødeindkaldelser, dagsordener, mødeændringer og praktiske oplysninger",
    tone: "teal",
  },
  COM: {
    short: "Kommissionen",
    label: "Kommissionsdokument (COM) · Commission Document",
    tone: "violet",
  },
  SWD: {
    short: "Kommissionen",
    label:
      "Arbejdsdokument fra Kommissionens tjenestegrene (SWD) · Staff Working Document",
    tone: "violet",
  },
  SEC: {
    short: "Kommissionen",
    label: "Dokument fra Kommissionens generalsekretariat (SEC)",
    tone: "violet",
  },
  JOIN: {
    short: "Kommissionen",
    label: "Fælles meddelelse (JOIN)",
    tone: "violet",
  },
  PE: {
    short: "Parlamentet",
    label: "Dokument i Europa-Parlamentets serie (PE)",
    tone: "rose",
  },
  "PE-CONS": {
    short: "Fælles tekst",
    label: "Fælles tekst fra Europa-Parlamentet og Rådet (PE-CONS)",
    tone: "rose",
  },
};
export function documentType(series: string) {
  return (
    documentTypes[series] ?? {
      short: series || "Dokument",
      label: "Officiel dokumentserie " + series,
      tone: "slate" as Tone,
    }
  );
}

/** Series chip colours: ST, WK and CM have their own, the Commission's series share one. */
const seriesChips: Record<string, string> = {
  ST: "bg-series-st text-series-st-ink",
  WK: "bg-series-wk text-series-wk-ink",
  CM: "bg-series-cm text-series-cm-ink",
  COM: "bg-series-com text-series-com-ink",
  SWD: "bg-series-com text-series-com-ink",
  SEC: "bg-series-com text-series-com-ink",
  JOIN: "bg-series-com text-series-com-ink",
};
export function seriesChipClass(series: string) {
  return seriesChips[series] ?? "bg-series-other text-series-other-ink";
}

/**
 * EU Law Tracker names documents by their file name or reference, with the official subject in
 * parentheses: "ST_15727_2026_REV_1 (Provisional agenda)", "SWD/2026/591/FINAL (Impact assessment)".
 * The file name is not a title.
 */
const fileLabel = /^[A-Z]{2,7}(?:[_/][A-Z0-9]+){2,}\s*(?:\((.*)\))?\s*$/;
export function isFileLabel(title: string) {
  return fileLabel.test(title.replace(/\s+/g, " ").trim());
}
/** A readable, original title: the subject of a file-name label, otherwise the short title. */
export function readableTitle(title: string) {
  const t = title.replace(/\s+/g, " ").trim();
  const m = t.match(fileLabel);
  return shortTitle(m ? (m[1] ?? "") : t);
}
/** A short handle of a base document to paste elsewhere: "ST 12969/2026" -> "st12969". */
export function documentHandle(base: string) {
  const m = base.match(/^([A-Z][A-Z-]*) (\d+)\/\d{4}\b/);
  return m
    ? m[1].toLowerCase().replace(/-/g, "") + m[2]
    : base.replace(/\s+/g, "").toLowerCase();
}
/** An Outlook search (Danish Outlook) for mails with the document attached:
 * vedhæftetfil:"st15648" harvedhæftedefiler:ja */
export function outlookSearch(base: string) {
  return 'vedhæftetfil:"' + documentHandle(base) + '" harvedhæftedefiler:ja';
}
/** The formatted number of a version: "ST 15727/2026 REV 1"; the initial version has no suffix. */
export function versionNumber(base: string, label: string | null | undefined) {
  const l = (label ?? "").trim();
  return !l || l === "INIT" || l === "UNSPECIFIED" || base.endsWith(" " + l)
    ? base
    : base + " " + l;
}

/** Topic of a document, from the PDF heading, the source's subject label or literal title words.
 * A reference to an agenda item ("… meeting on 22 September 2026 (agenda item 2.)", "dagsordenspunkt")
 * does not make a document an agenda; the later patterns decide its topic. */
const topics: [RegExp, string][] = [
  [
    /provisional agenda|draft agenda|\bagenda\b(?!\s*(items?|points?)\b)|dagsorden(?!s?punkt)/i,
    "Dagsorden",
  ],
  [/four[- ]column|4-column/i, "Firkolonnedokument"],
  [/compromise|kompromis/i, "Kompromistekst"],
  [/mandate for negotiations|partial mandate|forhandlingsmandat/i, "Mandat"],
  [/general approach|generel indstilling/i, "Generel indstilling"],
  [
    /position of the council|council['’]s position|rådets holdning|standpunkt des rates/i,
    "Rådets holdning",
  ],
  [/trilogue|trilog/i, "Trilog"],
  [/outcome of (the )?proceedings|debriefing|outcome of the/i, "Resultat"],
  [/presidency flash|\bflash\b/i, "Flash fra formandskabet"],
  [/progress report|state of play|statusrapport/i, "Status"],
  [/policy debate|orientation debate|debate/i, "Politisk drøftelse"],
  [/non-paper|position paper/i, "Non-paper"],
  [/\bcomments?\b|bemærkninger|questions/i, "Bemærkninger"],
  [/presentation|præsentation/i, "Præsentation"],
  [/impact assessment|konsekvensanalyse|scrutiny board/i, "Konsekvensanalyse"],
  [
    /consultation of the european economic|consultation of the committee|høring/i,
    "Høring",
  ],
  [/\bopinion\b|udtalelse/i, "Udtalelse"],
  [/adoption of the legislative act|voting result|vedtagelse/i, "Vedtagelse"],
  [/cover note|følgeskrivelse/i, "Følgeskrivelse"],
  [/\bannex(es)?\b|bilag/i, "Bilag"],
  [/i\/a item note|'i' item note|‘i’ item note|i item note/i, "Punktnotat"],
  [/proposal for|forslag til|vorschlag/i, "Forslag"],
  [/\bnote\b|notat/i, "Notat"],
];
export function topicOf(...texts: (string | null | undefined)[]) {
  for (const text of texts) {
    if (!text) continue;
    for (const [pattern, label] of topics) if (pattern.test(text)) return label;
  }
  return null;
}

const separators = [" - ", " – ", " — "];

/**
 * A short, meaningful title. Council titles usually repeat the whole proposal title before the part
 * that says what the document is ("… repealing Regulation (EU) No 952/2013 - Four column table").
 * Austrian EU database titles use "/" instead ("… (Public Procurement Act)/Comments by Poland").
 */
export function shortTitle(title: string) {
  let t = title.replace(/\s+/g, " ").trim();
  if (!t) return "";
  // A trailing reference block, "[ref. 2026/0265 (COD) - COM (2026) 590 final - 12969/26 + ADD 1-5]",
  // only repeats numbers; its dashes must not be read as the title's separator.
  t = t.replace(/\s*\[\s*(ref|réf|doc)\b[^\]]*\]?\s*$/i, "").trim();
  // "Public Procurement Act: Proposal for a REGULATION …" carries a short name before the proposal.
  t = t.replace(/^[^:]{3,60}:\s+(?=(draft )?proposal for)/i, "");
  t = t
    .replace(/^PERMANENT REPRESENTATIVES COMMITTEE \(Part 1\)/i, "Coreper I")
    .replace(/^PERMANENT REPRESENTATIVES COMMITTEE \(Part 2\)/i, "Coreper II")
    .replace(/^COUNCIL OF THE EUROPEAN UNION \((.+)\)$/i, "Rådsmøde ($1)");
  // Commission documents name what they are before the proposal they accompany:
  // "COMMISSION STAFF WORKING DOCUMENT EXECUTIVE SUMMARY … Accompanying the document Proposal …".
  const accompanying = t.search(
    /\s(accompanying the document|accompanying document to|ledsagedokument til)\b/i,
  );
  if (accompanying > 0) {
    const head = t.slice(0, accompanying).trim();
    const own = head
      .replace(
        /^(commission staff working document|arbejdsdokument fra kommissionens tjenestegrene)\b\s*/i,
        "",
      )
      .trim();
    return sentenceCase(own.length >= 3 ? own : head);
  }
  // "Consultation of the European Economic and Social Committee by the Council on a Proposal for a
  // Regulation …": the part before the long proposal title says what the document is.
  const about = t.search(
    /\s(on|regarding|concerning|om|vedrørende) (a |an |the |et |en )?(draft )?(proposal for|forslag til)\b/i,
  );
  if (about >= 10 && about <= 140 && t.length - about > 60)
    return sentenceCase(t.slice(0, about).trim());
  // The last segment after a separator, when everything before it is a long proposal title.
  const cut = Math.max(
    ...separators.map((s) => t.lastIndexOf(s)),
    t.search(/(?<=[)a-z])\/(?=[A-Z])(?!.*(?<=[)a-z])\/(?=[A-Z]))/),
  );
  if (cut > 60) {
    const tail = t
      .slice(cut)
      .replace(/^\s*[-–—/]\s*/, "")
      .trim();
    const head = t.slice(0, cut);
    if (
      tail.length >= 3 &&
      tail.length <= 180 &&
      // A segment of words, not only a number or reference.
      /[a-zæøå]{3}/i.test(tail.replace(/\b(ADD|COR|REV|INIT)\b/g, "")) &&
      /(proposal for|regulation|directive|decision|forordning|direktiv)/i.test(
        head,
      )
    )
      return tail.charAt(0).toUpperCase() + tail.slice(1);
  }
  if (/^(draft )?(proposal for a|forslag til)/i.test(t) && t.length > 120)
    return "";
  return sentenceCase(t);
}

/** "RESUMÉ AF RAPPORTEN OM KONSEKVENSANALYSEN" -> "Resumé af rapporten om konsekvensanalysen".
 * Only a title written entirely in capitals is changed. */
function sentenceCase(text: string) {
  const letters = text.replace(/[^\p{L}]/gu, "");
  if (letters.length < 8 || letters !== letters.toUpperCase()) return text;
  const lower = text.toLocaleLowerCase("da");
  return lower.charAt(0).toLocaleUpperCase("da") + lower.slice(1);
}

/** Senders and recipients in short Danish form. Personal names are dropped, bodies kept. */
const parties: [RegExp, string][] = [
  [/presidency|formandskab/i, "Formandskabet"],
  [
    /general secretariat|secretary-general of the council|generalsekret\S* for rådet|rådets generalsekretariat/i,
    "Rådets generalsekretariat",
  ],
  [/european commission|commission|kommissionen/i, "Kommissionen"],
  [
    /permanent representatives committee|coreper|de faste repræsentanters/i,
    "Coreper",
  ],
  [/delegations|delegationerne/i, "Delegationerne"],
  [/european parliament|europa-parlamentet/i, "Europa-Parlamentet"],
  [/^council$|^the council$|^rådet$/i, "Rådet"],
];
export function party(value: string | null | undefined) {
  if (!value) return null;
  let v = value.replace(/\s+/g, " ").trim();
  const working = v.match(/working party on [^,;]+/i);
  if (working) return working[0].replace(/^working party/i, "Working Party");
  for (const [pattern, label] of parties) if (pattern.test(v)) return label;
  v = v.replace(/^(mr|ms|mrs|hr\.|fru)\s+/i, "");
  return v.length > 70 ? v.slice(0, 67) + "…" : v;
}

const countries: Record<string, string> = {
  austria: "Østrig",
  belgium: "Belgien",
  bulgaria: "Bulgarien",
  croatia: "Kroatien",
  cyprus: "Cypern",
  czechia: "Tjekkiet",
  "czech republic": "Tjekkiet",
  denmark: "Danmark",
  estonia: "Estland",
  finland: "Finland",
  france: "Frankrig",
  germany: "Tyskland",
  greece: "Grækenland",
  hungary: "Ungarn",
  ireland: "Irland",
  italy: "Italien",
  latvia: "Letland",
  lithuania: "Litauen",
  luxembourg: "Luxembourg",
  malta: "Malta",
  netherlands: "Nederlandene",
  "the netherlands": "Nederlandene",
  poland: "Polen",
  portugal: "Portugal",
  romania: "Rumænien",
  slovakia: "Slovakiet",
  slovenia: "Slovenien",
  spain: "Spanien",
  sweden: "Sverige",
};
/** A sender named in the title itself, e.g. "Comments by Poland" or "Presentation by the Commission". */
const codes: Record<string, string> = {
  AT: "Østrig",
  BE: "Belgien",
  BG: "Bulgarien",
  HR: "Kroatien",
  CY: "Cypern",
  CZ: "Tjekkiet",
  DK: "Danmark",
  EE: "Estland",
  FI: "Finland",
  FR: "Frankrig",
  DE: "Tyskland",
  EL: "Grækenland",
  HU: "Ungarn",
  IE: "Irland",
  IT: "Italien",
  LV: "Letland",
  LT: "Litauen",
  LU: "Luxembourg",
  MT: "Malta",
  NL: "Nederlandene",
  PL: "Polen",
  PT: "Portugal",
  RO: "Rumænien",
  SK: "Slovakiet",
  SI: "Slovenien",
  ES: "Spanien",
  SE: "Sverige",
};
export function senderFromTitle(title: string) {
  const code = title.match(
    /^([A-Z]{2})\b(?= (general )?(comments|non-paper|position|proposal|drafting|questions))/i,
  );
  if (code && codes[code[1].toUpperCase()]) return codes[code[1].toUpperCase()];
  const m = title.match(
    /\b(?:by|from) (?:the )?([A-Z][A-Za-z ]{2,40}?)(?:$|[,.;:(/]| on | and | in | at )/,
  );
  if (!m) return null;
  const name = m[1].trim().toLowerCase();
  if (countries[name]) return countries[name];
  if (/^(presidency|commission|council|general secretariat)/.test(name))
    return party(m[1]);
  return null;
}

export type Header = {
  kind: string | null;
  from: string | null;
  to: string | null;
  subject: string | null;
};

const kinds: Record<string, string> = {
  "COVER NOTE": "Følgeskrivelse",
  NOTE: "Notat",
  "INFORMATION NOTE": "Informationsnotat",
  PROPOSAL: "Forslag",
  "OUTCOME OF PROCEEDINGS": "Resultat",
  REPORT: "Rapport",
  OPINION: "Udtalelse",
  "I/A ITEM NOTE": "Punktnotat",
  '"I/A" ITEM NOTE': "Punktnotat",
  '"I" ITEM NOTE': "Punktnotat",
  "“I/A” ITEM NOTE": "Punktnotat",
  "“I” ITEM NOTE": "Punktnotat",
  "WORKING DOCUMENT": "Arbejdsdokument",
  CONTRIBUTION: "Bidrag",
  FØLGESKRIVELSE: "Følgeskrivelse",
  NOTAT: "Notat",
  FORSLAG: "Forslag",
  "RESULTAT AF DRØFTELSERNE": "Resultat",
};

/**
 * The heading block of a Council document's first page, as extracted by pdftotext -layout:
 *   COVER NOTE
 *   From:      Secretary-General of the European Commission, signed by …
 *   To:        Ms … , Secretary-General of the Council of the European Union
 *   Subject:   ANNEX to the Proposal for a Regulation …
 * Danish documents use "fra:", "til:" and "Vedr.:". Continuation lines are indented.
 */
export function parseHeader(text: string | null | undefined): Header {
  const empty = { kind: null, from: null, to: null, subject: null };
  if (!text) return empty;
  const lines = text.split("\n");
  const fields: Record<string, string> = {};
  let current: string | null = null;
  let kind: string | null = null;
  for (const raw of lines.slice(0, 120)) {
    const line = raw.replace(/\s+$/, "");
    const label = line.match(
      // WK documents indent the heading block by one space (" From:", " Subject:").
      /^\s{0,3}(From|To|Subject|fra|til|Vedr\.|Vedrørende|No\. prev\. doc\.|No\. Cion doc\.|N° Cion doc\.|date of receipt|modtaget|Komm\. dok\. nr\.)\s*:\s*(.*)$/i,
    );
    if (label) {
      const key = label[1].toLowerCase().replace(/\.$/, "");
      current =
        (
          {
            fra: "from",
            til: "to",
            vedr: "subject",
            vedrørende: "subject",
          } as Record<string, string>
        )[key] ?? key;
      fields[current] = label[2].trim();
      continue;
    }
    if (!line.trim()) {
      if (current === "subject" && fields.subject) break;
      current = null;
      continue;
    }
    if (current && /^\s{6,}\S/.test(line)) {
      fields[current] = (fields[current] + " " + line.trim()).trim();
      continue;
    }
    current = null;
    const caps = line.trim();
    if (
      !kind &&
      /^[A-ZÆØÅ"“”/ ]{4,40}$/.test(caps) &&
      !/EUROPEAN|UNION|COUNCIL OF THE/.test(caps)
    )
      kind = caps;
  }
  const subject = fields.subject?.replace(/\s+/g, " ").trim() || null;
  const from = fields.from
    ?.replace(/,? signed by .*$/i, "")
    .replace(/^.*?på vegne af\s+/i, "");
  const to = fields.to
    ?.replace(/^(mr|ms|mrs)\s+[^,]+,\s*/i, "")
    .replace(/^[^,]+?,\s*(?=generalsekretær)/i, "");
  return {
    kind: kind ? (kinds[kind] ?? null) : null,
    from: party(from),
    to: party(to),
    subject,
  };
}

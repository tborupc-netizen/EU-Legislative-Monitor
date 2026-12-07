// Case page corrections (December 2026): readable titles of reference-heavy and Commission titles,
// the copyable document handle, English body names and the timeline's placement of documents
// without a meeting. Synthetic inputs in the shapes the sources use. Run: node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

const { readableTitle, documentHandle, outlookSearch, topicOf, documentType } = await import("../../web/lib/present.ts");
const { englishBodyName, englishNamesByCode, noticeTitle, readableEnglishBody } = await import("../../web/lib/body-names.ts");
const { feedOf } = await import("../../web/lib/feed.ts");
const { austrianFileLink, austrianFiles, austrianFileLabel, evidenceLink, euDkStatusLink } = await import(
  "../../web/lib/document-labels.ts"
);

test("a trailing reference block is not the title; the part before the proposal is", () => {
  const title =
    "Consultation of the European Economic and Social Committee by the Council on a Proposal for a Regulation of " +
    "the European Parliament and of the Council on synthetic markets, repealing Directives 2099/1/EU and 2099/2/EU " +
    "(Synthetic Markets Act) [ref. 2099/0001 (COD) - COM (2099) 1 final - 10001/99 + ADD 1-5]";
  const short = readableTitle(title);
  assert.equal(short, "Consultation of the European Economic and Social Committee by the Council");
  assert.equal(topicOf(short), "Høring");
});

test("a separator inside a long title still gives its last segment, but never a bare reference", () => {
  const head = "Proposal for a Regulation of the European Parliament and of the Council on synthetic markets";
  assert.equal(readableTitle(head + " - Four column table"), "Four column table");
  assert.notEqual(readableTitle(head + " and something more - 10001/99 + ADD 1-5"), "10001/99 + ADD 1-5");
});

test("a Commission staff working document is named by its own part, not the proposal it accompanies", () => {
  assert.equal(
    readableTitle(
      "ARBEJDSDOKUMENT FRA KOMMISSIONENS TJENESTEGRENE RESUMÉ AF RAPPORTEN OM KONSEKVENSANALYSEN Ledsagedokument til " +
        "Forslag til EUROPA-PARLAMENTETS OG RÅDETS FORORDNING om syntetiske markeder (forordningen om syntetiske markeder)",
    ),
    "Resumé af rapporten om konsekvensanalysen",
  );
  assert.equal(
    readableTitle(
      "COMMISSION STAFF WORKING DOCUMENT EXECUTIVE SUMMARY OF THE IMPACT ASSESSMENT REPORT Accompanying the document " +
        "Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL on synthetic markets",
    ),
    "Executive summary of the impact assessment report",
  );
  // Nothing of its own: the kind of document stands in.
  assert.equal(
    readableTitle("COMMISSION STAFF WORKING DOCUMENT Accompanying the document Proposal for a Regulation on synthetic markets"),
    "Commission staff working document",
  );
});

test("a long Danish proposal title is not a short title", () => {
  const t = "Forslag til EUROPA-PARLAMENTETS OG RÅDETS FORORDNING om syntetiske markeder, om ophævelse af direktiv 2099/1/EU og 2099/2/EU og om ændring af forordning (EU) 2099/3";
  assert.equal(readableTitle(t), "");
});

test("the document handle is the lower-case series and number without the year", () => {
  assert.equal(documentHandle("ST 12969/2026"), "st12969");
  assert.equal(documentHandle("WK 1496/2026"), "wk1496");
  assert.equal(documentHandle("PE-CONS 12/2026"), "pecons12");
});

test("the copy button gives an Outlook search for mails with the document attached", () => {
  assert.equal(outlookSearch("ST 15648/2026"), 'vedhæftetfil:"st15648" harvedhæftedefiler:ja');
  assert.equal(outlookSearch("WK 1496/2026"), 'vedhæftetfil:"wk1496" harvedhæftedefiler:ja');
});

test("the series tooltips carry the explanations", () => {
  assert.match(documentType("ST").description, /kompromistekster/);
  assert.match(documentType("WK").description, /medlemsstatskommentarer/);
  assert.match(documentType("CM").description, /dagsordener/);
  assert.match(documentType("COM").label, /Commission Document/);
  assert.match(documentType("SWD").label, /Staff Working Document/);
});

test("German body names from the Austrian EU database are shown in English", () => {
  assert.equal(
    englishBodyName('Rat "Wettbewerbsfähigkeit (Binnenmarkt, Industrie, Forschung und Raumfahrt)"'),
    "Competitiveness Council (Internal Market, Industry, Research and Space)",
  );
  assert.equal(englishBodyName("Ausschuss der Ständigen Vertreter (AStV) - 1. Teil"), "Coreper I");
  assert.equal(englishBodyName("Ausschuss der Ständigen Vertreter (AStV) - 2. Teil"), "Coreper II");
  assert.equal(englishBodyName('Gruppe "Zollunion"'), "Working Party on Customs Union");
  assert.equal(englishBodyName("Working Party on Public Procurement"), "Working Party on Public Procurement");
  // An unknown German name is kept rather than guessed.
  assert.equal(englishBodyName('Gruppe "Unbekannt"'), 'Gruppe "Unbekannt"');
  assert.equal(englishBodyName('Gruppe "Wettbewerbsfähigkeit und Unbekanntes"'), 'Gruppe "Wettbewerbsfähigkeit und Unbekanntes"');
});

test("German working party names are translated part by part when every part is known", () => {
  assert.equal(
    englishBodyName('Gruppe "Wettbewerbsfähigkeit und Wachstum" – Binnenmarkt'),
    "Working Party on Competitiveness and Growth (Internal Market)",
  );
  assert.equal(
    englishBodyName('Gruppe "Wettbewerbsfähigkeit und Wachstum (Öffentliches Auftragswesen)"'),
    "Working Party on Competitiveness and Growth (Public Procurement)",
  );
});

test("a group naming the Council and Coreper is shown as both bodies", () => {
  assert.equal(
    englishBodyName('Rat "Wettbewerbsfähigkeit (Binnenmarkt, Industrie, Forschung und Raumfahrt)", Ausschuss der Ständigen Vertreter (AStV) - 1. Teil'),
    "Competitiveness Council (Internal Market, Industry, Research and Space) / Coreper I",
  );
});

test("an English name from an agenda of the same working party is preferred over a translation", () => {
  const known = englishNamesByCode([
    { meeting_id: "at:WWBIN:2099-12-02", body: "ATT. WORKING PARTY ON COMPETITIVENESS AND GROWTH (Internal Market) - SYNTHETIC MARKETS ACT" },
    { meeting_id: "at:WWBIN:2099-11-20", body: 'Gruppe "Wettbewerbsfähigkeit und Wachstum" – Binnenmarkt' },
    { meeting_id: "event:2099_1.2099-12-03_DELIB_byCONSIL", body: "Council" },
  ]);
  assert.deepEqual([...known], [["WWBIN", "Working Party on Competitiveness and Growth (Internal Market)"]]);
  assert.equal(englishBodyName('Gruppe "Irgendetwas"', known.get("WWBIN")), "Working Party on Competitiveness and Growth (Internal Market)");
});

test("names in capitals are written normally, with the attachés format in parentheses", () => {
  assert.equal(
    readableEnglishBody("ATT. WORKING PARTY ON COMPETITIVENESS AND GROWTH (Internal Market) - SYNTHETIC MARKETS ACT"),
    "Working Party on Competitiveness and Growth (Internal Market) (attachés) – Synthetic Markets Act",
  );
  assert.equal(readableEnglishBody("Working Party on Public Procurement"), "Working Party on Public Procurement");
  assert.equal(readableEnglishBody("Coreper (Part 1)"), "Coreper (Part 1)");
  assert.equal(readableEnglishBody("EU TRADE POLICY COMMITTEE"), "EU Trade Policy Committee");
});

test("a meeting notice's title names the body and file without date, time and venue", () => {
  assert.equal(
    noticeTitle("ATT. WORKING PARTY ON COMPETITIVENESS AND GROWTH (Internal Market) - SYNTHETIC MARKETS ACT Date: 2 December 2099 Time: 10:00 Venue: COUNCIL JUSTUS LIPSIUS BUILDING Rue de la Loi 175, 1048 BRUSSELS"),
    "Working Party on Competitiveness and Growth (Internal Market) (attachés) – Synthetic Markets Act",
  );
  assert.equal(noticeTitle("Presidency compromise text"), null);
});

const version = (id, date, meetings = []) => ({ id, base: id, label: "INIT", date, meetings, releases: [] });
const block = (id, date, confidence = "confirmed") => ({ id, date, endDate: null, timing: "past", confidence, cancelled: false, kind: "Arbejdsgruppe", forum: "", agenda: [] });

test("documents without a meeting are placed by date between the meetings, each run with its own heading", () => {
  const blocks = { a: block("a", "2026-11-20"), b: block("b", "2026-10-10") };
  const meeting = (id) => ({ id, date: blocks[id].date, body: "", confidence: "confirmed" });
  const docs = [
    { id: "ST 1/2026", versions: [version("ST 1/2026", "2026-11-25")] },
    { id: "WK 2/2026", versions: [version("WK 2/2026", "2026-11-18", [meeting("a")])] },
    { id: "WK 3/2026", versions: [version("WK 3/2026", "2026-11-01")] },
    { id: "WK 4/2026", versions: [version("WK 4/2026", "2026-10-20")] },
    { id: "WK 5/2026", versions: [version("WK 5/2026", "2026-10-10")] },
    { id: "WK 6/2026", versions: [version("WK 6/2026", "2026-10-01", [meeting("b")])] },
    { id: "CM 7/2026", versions: [version("CM 7/2026", "")] },
  ];
  const feed = feedOf(docs, blocks);
  assert.deepEqual(
    feed.map((g) => [g.info ? g.info.id : "loose", g.rows.map((r) => r.base)]),
    [
      ["loose", ["ST 1/2026"]],
      ["a", ["WK 2/2026"]],
      ["loose", ["WK 3/2026", "WK 4/2026"]],
      // A document dated on a meeting's day, but not linked to it, comes after that meeting.
      ["b", ["WK 6/2026"]],
      ["loose", ["WK 5/2026", "CM 7/2026"]],
    ],
  );
  assert.deepEqual(feed[2].range, ["2026-11-01", "2026-10-20"]);
  // Every group has its own key, and no document is dropped.
  assert.equal(new Set(feed.map((g) => g.key)).size, feed.length);
  assert.equal(feed.flatMap((g) => g.rows).length, docs.length);
});

test("a document with versions both with and without a meeting appears under both", () => {
  const blocks = { a: block("a", "2026-11-20") };
  const docs = [{
    id: "ST 9/2026",
    versions: [version("ST 9/2026 REV 1", "2026-11-30"), version("ST 9/2026", "2026-11-10", [{ id: "a", date: "2026-11-20", body: "", confidence: "confirmed" }])],
  }];
  const feed = feedOf(docs, blocks);
  assert.deepEqual(feed.map((g) => g.info?.id ?? "loose"), ["loose", "a"]);
});

test("a document under a confirmed meeting is not repeated under a probable one on another date", () => {
  // As ST 15648/2026: INIT and REV 1 confirmed for the Council on 3 December, INIT also assigned to a
  // session on 4 December in the Austrian EU database (probable treatment of the case).
  const blocks = { c: block("c", "2099-12-03"), p: block("p", "2099-12-04", "probable") };
  const at = (id) => ({ id, date: blocks[id].date, body: "", confidence: blocks[id].confidence });
  const docs = [
    { id: "ST 9/2099", versions: [version("ST 9/2099 REV 1", "2099-11-17", [at("c")]), version("ST 9/2099", "2099-11-16", [at("c"), at("p")])] },
    { id: "WK 8/2099", versions: [version("WK 8/2099", "2099-11-30", [at("p")])] },
  ];
  const feed = feedOf(docs, blocks);
  assert.deepEqual(feed.map((g) => [g.info.id, g.rows.map((r) => r.base)]), [["p", ["WK 8/2099"]], ["c", ["ST 9/2099"]]]);
  // The row under the confirmed meeting carries both versions.
  assert.equal(feed[1].rows[0].versions.length, 2);
  // Without any other document the probable block disappears from the feed.
  assert.deepEqual(feedOf(docs.slice(0, 1), blocks).map((g) => g.info.id), ["c"]);
});

test("a public English PDF in the Austrian EU database is linked only at its exact address", () => {
  const pdf = "https://www.parlament.gv.at/dokument/XXVIII/EU/105993/imfname_11708943.pdf";
  assert.equal(austrianFileLink(pdf), pdf);
  for (const bad of [
    "http://www.parlament.gv.at/dokument/XXVIII/EU/105993/imfname_11708943.pdf",
    "https://parlament.gv.at.example.org/dokument/XXVIII/EU/105993/a.pdf",
    "https://user:pw@www.parlament.gv.at/dokument/XXVIII/EU/105993/a.pdf",
    "https://www.parlament.gv.at/dokument/XXVIII/EU/105993/a.pdf?download=1",
    "https://www.parlament.gv.at/dokument/XXVIII/EU/105993/a.docx",
    "https://www.parlament.gv.at/gegenstand/XXVIII/EU/105993",
    "javascript:alert(1)",
    null,
  ])
    assert.equal(austrianFileLink(bad), null, String(bad));
  // The item page stays an evidence link; a file address is not one.
  assert.equal(evidenceLink("https://www.parlament.gv.at/gegenstand/XXVIII/EU/105993"),
    "https://www.parlament.gv.at/gegenstand/XXVIII/EU/105993");
  assert.equal(evidenceLink(pdf), null);
});

test("a multilingual PDF in the Austrian EU database is linked when the version has no English one", () => {
  // Rows of monitor_source_files (December 2026): 'en' for an English copy, 'mul' for a copy the
  // database gives as "mehrsprachig" (for example ST 16880/26). Synthetic numbers.
  const at = (n) => `https://www.parlament.gv.at/dokument/XXVIII/EU/${n}/imfname_${n}.pdf`;
  const files = austrianFiles([
    { version_id: "ST 1/2099 INIT", language: "mul", url: at(1) },
    { version_id: "ST 2/2099 INIT", language: "mul", url: at(2) },
    { version_id: "ST 2/2099 INIT", language: "en", url: at(3) },
    { version_id: "ST 3/2099 INIT", language: "en", url: at(4) },
    { version_id: "ST 3/2099 INIT", language: "mul", url: at(5) },
    { version_id: "ST 4/2099 INIT", language: "de", url: at(6) },
    { version_id: "ST 5/2099 INIT", language: "mul", url: "https://example.org/dokument/XXVIII/EU/7/a.pdf" },
    { version_id: null, language: "mul", url: at(8) },
  ]);
  assert.deepEqual(Object.fromEntries(files), {
    "ST 1/2099 INIT": { url: at(1), language: "mul" },
    // English first, in either order of the rows.
    "ST 2/2099 INIT": { url: at(3), language: "en" },
    "ST 3/2099 INIT": { url: at(4), language: "en" },
  });
  const english = austrianFileLabel(files.get("ST 3/2099 INIT"), "ST 3/2099 INIT");
  assert.equal(english.chip, "EN · AT");
  assert.match(english.aria, /^Åbn PDF på engelsk – ST 3\/2099 INIT/);
  const multilingual = austrianFileLabel(files.get("ST 1/2099 INIT"), "ST 1/2099 INIT");
  assert.equal(multilingual.chip, "PDF · AT");
  assert.match(multilingual.aria, /^Åbn flersproget PDF – ST 1\/2099 INIT/);
  assert.match(multilingual.title, /flersproget/);
  assert.doesNotMatch(multilingual.title + multilingual.aria, /engelsk/);
});

test("a document that refers to an agenda item is not an agenda", () => {
  // Shape of a WK title in the Austrian EU database (synthetic file name and countries).
  const comments = readableTitle(
    "Synthetic Markets Act – Initial comments and questions from Member States (AT, DK, SE) on doc. 10001/99 INIT " +
      "following the Working Party on Competitiveness and Growth (Internal Market) meeting on 22 September 2099 (agenda item 2.)",
  );
  assert.equal(topicOf(comments), "Bemærkninger");
  assert.equal(topicOf("Notat om dagsordenspunkt 3"), "Notat");
  assert.equal(topicOf("Presidency note on agenda points 4 and 5"), "Notat");
  // Real agendas keep their topic.
  assert.equal(topicOf("Provisional agenda"), "Dagsorden");
  assert.equal(topicOf("Draft agenda for the meeting"), "Dagsorden");
  assert.equal(topicOf("Revised agenda"), "Dagsorden");
  assert.equal(topicOf("Dagsorden"), "Dagsorden");
});

test("the COM number links to the eu.dk status sheet only at its exact address", () => {
  const sheet = "https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/index.htm";
  assert.equal(euDkStatusLink(sheet), sheet);
  for (const bad of [
    "http://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/index.htm",
    "https://eu.dk.example.org/samling/20261/kommissionsforslag/kom(2026)0590/index.htm",
    "https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/index.htm?x=1",
    "https://www.eu.dk/samling/20263/kommissionsforslag/kom(2026)0590/index.htm",
    "https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)590/index.htm",
    "https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/bilag/1/index.htm",
    "javascript:alert(1)",
    undefined,
    null,
  ])
    assert.equal(euDkStatusLink(bad), null, String(bad));
});

test("the storage overview groups the database and estimates the room for cases", async () => {
  const { summarize, estimate, limitBytes, level, mb, MB } = await import("../../web/lib/storage.ts");
  const rows = [
    { schema_name: null, table_name: "database", bytes: 100 * MB },
    { schema_name: "monitor", table_name: "text_page", bytes: 30 * MB },
    { schema_name: "monitor", table_name: "collector_checkpoint", bytes: 20 * MB },
    { schema_name: "monitor", table_name: "source_observation", bytes: 10 * MB },
    { schema_name: "monitor", table_name: "rss_payload", bytes: 15 * MB },
    { schema_name: "public", table_name: "monitor_watches", bytes: 0 },
    { schema_name: "checkpoint", table_name: "raw", bytes: 60 * MB },
    { schema_name: "checkpoint", table_name: "compressed", bytes: 9 * MB },
  ];
  const s = summarize(rows);
  assert.equal(s.total, 100 * MB);
  assert.equal(s.checkpointRaw, 60 * MB);
  const by = Object.fromEntries(s.areas.map((a) => [a.key, a.bytes / MB]));
  assert.deepEqual(by, { text: 30, checkpoints: 20, evidence: 10, rss: 15, system: 25 });
  // 60 MB grows with the 4 cases (15 MB each); 40 MB is shared.
  const e = estimate(s, 4, limitBytes(undefined));
  assert.equal(e.perCase, 15 * MB);
  assert.equal(e.at(20), 340 * MB);
  assert.equal(e.capacity, 30); // (500 - 40) / 15
  assert.equal(limitBytes("8192"), 8192 * MB);
  assert.equal(limitBytes("nonsense"), 500 * MB);
  assert.deepEqual([level(50), level(70), level(95)], ["ok", "warning", "critical"]);
  assert.equal(mb(1.25 * MB), "1,3 MB");
  assert.equal(estimate(s, 0, 500 * MB).capacity, null);
});

// Populærtitel and the status sheet's title (4 December 2026).
const { caseLabel, caseTitle, cleanLabel, LABEL_MAX } = await import("../../web/lib/format.ts");

test("a populærtitel is trimmed, collapsed and refused when too long, never cut", () => {
  assert.equal(cleanLabel("  Digital \n Networks   Act "), "Digital Networks Act");
  assert.equal(cleanLabel(""), null);
  assert.equal(cleanLabel("   "), null);
  assert.equal(cleanLabel(null), null);
  assert.equal(cleanLabel("x".repeat(LABEL_MAX)), "x".repeat(LABEL_MAX));
  assert.equal(cleanLabel("x".repeat(LABEL_MAX + 1)), undefined);
  // Characters, not UTF-16 units: Danish letters and emoji count once.
  assert.equal(cleanLabel("æ".repeat(LABEL_MAX)), "æ".repeat(LABEL_MAX));
});

test("the sidebar shows the user's name, else the known name, the short title or the number", () => {
  assert.equal(caseLabel("2026/0286(COD)", { label: "Kids-act", short_title: null }), "Kids-act");
  assert.equal(caseLabel("2026/0265(COD)", { label: null, short_title: null }), "Udbudsforordningen");
  assert.equal(caseLabel("2099/0001(COD)", { label: null, short_title: "Synthetic Act" }), "Synthetic Act");
  assert.equal(caseLabel("2099/0001(COD)", { label: null, short_title: null }), "2099/0001(COD)");
});

test("the case page heading is the status sheet's title from ODA when there is one", () => {
  const c = {
    title: "Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL EU KIDS ACT - 'EU Keeping Internet Digital Spaces Accountable and Trustworthy'",
    short_title: null,
  };
  assert.equal(
    caseTitle("2026/0286(COD)", { ...c, details: { ft_title: "Forslag til forordning EU KIDS ACT" } }),
    "Forslag til forordning EU KIDS ACT",
  );
  assert.equal(caseTitle("2026/0286(COD)", { ...c, details: {} }), c.title);
  assert.equal(caseTitle("2026/0286(COD)", { ...c, details: { ft_title: "  " } }), c.title);
  assert.equal(caseTitle("2026/0265(COD)", { ...c, details: null }), "Udbudsforordningen");
});

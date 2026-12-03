// Case page corrections (December 2026): readable titles of reference-heavy and Commission titles,
// the copyable document handle, English body names and the timeline's placement of documents
// without a meeting. Synthetic inputs in the shapes the sources use. Run: node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

const { readableTitle, documentHandle, topicOf, documentType } = await import("../../web/lib/present.ts");
const { englishBodyName } = await import("../../web/lib/body-names.ts");
const { feedOf } = await import("../../web/lib/feed.ts");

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
});

const version = (id, date, meetings = []) => ({ id, base: id, label: "INIT", date, meetings, releases: [] });
const block = (id, date) => ({ id, date, endDate: null, timing: "past", confidence: "confirmed", cancelled: false, kind: "Arbejdsgruppe", forum: "", agenda: [] });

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

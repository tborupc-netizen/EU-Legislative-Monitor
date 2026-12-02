// Phase 6E/7A: sender, recipient and subject from a document's first page (web/lib/present.ts).
// Synthetic first pages in the layout pdftotext -layout gives Council documents. Run: node --test tests/web/
import assert from "node:assert/strict";
import test from "node:test";

const { parseHeader } = await import("../../web/lib/present.ts");

test("an English cover note: sender without signature, recipient without name, wrapped subject", () => {
  const page = [
    "Council of the",
    "European Union",
    "                                                  Brussels, 9 September 2026",
    "COVER NOTE",
    "From:               Secretary-General of the European Commission,",
    "                    signed by Ms Example EXAMPLE, Director",
    "To:                 Ms Example EXAMPLE, Secretary-General of the Council of the",
    "                    European Union",
    "Subject:            Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND",
    "                    OF THE COUNCIL on synthetic markets",
    "",
    "Delegations will find attached document COM(2099) 901 final.",
  ].join("\n");
  const header = parseHeader(page);
  assert.equal(header.kind, "Følgeskrivelse");
  assert.equal(header.from, "Kommissionen");
  assert.equal(header.subject, "Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL on synthetic markets");
});

test("a Danish note", () => {
  const page = ["NOTAT", "fra:                Generalsekretariatet for Rådet", "til:                De Faste Repræsentanters Komité",
    "Vedr.:              Forslag til EUROPA-PARLAMENTETS OG RÅDETS FORORDNING om", "                    syntetiske markeder", ""].join("\n");
  const header = parseHeader(page);
  assert.equal(header.kind, "Notat");
  assert.equal(header.from, "Rådets generalsekretariat");
  assert.equal(header.subject, "Forslag til EUROPA-PARLAMENTETS OG RÅDETS FORORDNING om syntetiske markeder");
});

test("a WK document indents its heading block by one space (observed 2 December 2026)", () => {
  const page = ["WORKING DOCUMENT", " From:               General Secretariat of the Council", " To:                 Delegations",
    " N° Cion doc.:       12345/2099, ADD1", " Subject:            Synthetic Market Act:",
    "                     Presidency compromise text", ""].join("\n");
  const header = parseHeader(page);
  assert.equal(header.from, "Rådets generalsekretariat");
  assert.equal(header.subject, "Synthetic Market Act: Presidency compromise text");
});

test("a page without a heading block gives nothing", () => {
  assert.deepEqual(parseHeader("Some text\nwithout fields"), { kind: null, from: null, to: null, subject: null });
  assert.deepEqual(parseHeader(null), { kind: null, from: null, to: null, subject: null });
});

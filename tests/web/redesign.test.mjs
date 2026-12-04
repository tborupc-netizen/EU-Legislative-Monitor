// Redesign 2a: the derived phase (web/lib/phase.ts), readable titles (web/lib/present.ts) and the
// date words in the timeline (web/lib/format.ts). Synthetic inputs only. Run: node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

const { derivePhase, bodyFamily, bodyLabel, PHASE_EVENTS } = await import("../../web/lib/phase.ts");
const { isFileLabel, readableTitle, versionNumber } = await import("../../web/lib/present.ts");
const { relativeDay, shortDate, todayIso } = await import("../../web/lib/format.ts");

const today = "2026-12-02";
const states = (phase) => phase.steps.map((s) => s.state).join(",");

test("a case without status, events or meetings has no phase (the bar is hidden, nothing is guessed)", () => {
  assert.equal(derivePhase({ status: "Ukendt", events: [], meetings: [], today }), null);
  assert.equal(derivePhase({ status: "", events: [], meetings: [], today }), null);
});

test("a pending proposal without documented Council treatment is at the proposal stage", () => {
  const phase = derivePhase({ status: "Under behandling", events: [], meetings: [], today });
  assert.equal(phase.index, 0);
  assert.equal(phase.label, "Fremsat");
  assert.equal(states(phase), "current,upcoming,upcoming,upcoming,upcoming");
  assert.equal(phase.steps[0].since, null);
});

test("events and held, confirmed meetings document the phase and its first date", () => {
  const phase = derivePhase({
    status: "Under behandling",
    events: [
      { event_type: "ADP_PROPLEG_byCOM", event_date: "2026-09-09" },
      { event_type: "DELIB_WP_byCONSIL", event_date: "2026-09-30" },
      { event_type: "UNRELATED_EVENT", event_date: "2026-11-30" },
    ],
    meetings: [
      { date: "2026-09-17", timing: "past", confidence: "confirmed", families: ["wp"] },
      { date: "2026-11-18", timing: "past", confidence: "confirmed", families: ["coreper", "wp"] },
      // A probable meeting documents nothing.
      { date: "2026-10-01", timing: "past", confidence: "probable", families: ["council"] },
    ],
    today,
  });
  assert.equal(phase.index, 2);
  assert.equal(phase.label, "Coreper/Rådet");
  assert.equal(states(phase), "done,done,current,upcoming,upcoming");
  assert.deepEqual(phase.steps.map((s) => s.since), ["2026-09-09", "2026-09-17", "2026-11-18", null, null]);
});

test("a scheduled event or confirmed upcoming meeting is planned, not reached", () => {
  const phase = derivePhase({
    status: "Under behandling",
    events: [
      { event_type: "ADP_PROPLEG_byCOM", event_date: "2026-09-09" },
      { event_type: "NGT_INST_byEP_CONSIL_COM", event_date: "2027-01-20" },
      // An event without a date documents nothing.
      { event_type: "APR_R1_byCONSIL", event_date: null },
    ],
    meetings: [
      { date: "2026-12-03", timing: "upcoming_or_today", confidence: "confirmed", families: ["council"] },
      { date: "2026-12-10", timing: "upcoming_or_today", confidence: "confirmed", families: ["council"] },
    ],
    today,
  });
  assert.equal(phase.index, 0);
  assert.equal(phase.steps[2].planned, "2026-12-03");
  assert.equal(phase.steps[3].planned, "2027-01-20");
  assert.equal(phase.steps[4].planned, null);
  assert.equal(phase.steps[2].since, null);
});

test("the planned date is only shown for phases after the current one", () => {
  const phase = derivePhase({
    status: "Under behandling",
    events: [],
    meetings: [
      { date: "2026-11-18", timing: "past", confidence: "confirmed", families: ["coreper"] },
      { date: "2026-12-03", timing: "upcoming_or_today", confidence: "confirmed", families: ["council"] },
    ],
    today,
  });
  assert.equal(phase.index, 2);
  assert.equal(phase.steps[2].planned, null);
});

test("an adopted case has all five steps done, also when only the CELLAR status says so", () => {
  const phase = derivePhase({ status: "Vedtaget", events: [], meetings: [], today });
  assert.equal(phase.index, 4);
  assert.equal(phase.label, "Vedtaget");
  assert.equal(states(phase), "done,done,done,done,done");
});

test("a cancelled or undated confirmed meeting documents nothing", () => {
  const phase = derivePhase({
    status: "Ukendt",
    events: [],
    meetings: [
      { date: "2026-11-01", timing: "cancelled", confidence: "confirmed", families: ["coreper"] },
      { date: null, timing: "undated", confidence: "confirmed", families: ["wp"] },
    ],
    today,
  });
  assert.equal(phase, null);
});

test("the phase event list covers each phase", () => {
  for (const code of ["ADP_PROPLEG_byCOM", "DELIB_WP_byCONSIL", "DELIB_COREPER_byCONSIL", "NGT_INST_byEP_CONSIL_COM", "PUB_OJ"])
    assert.ok(PHASE_EVENTS.includes(code), code);
});

test("bodies are named by their normalized key, the name only as a fallback", () => {
  assert.equal(bodyFamily("wp:public-procurement", "Working Party on Public Procurement"), "wp");
  assert.equal(bodyLabel("coreper:1", "Coreper (Part 1)"), "Coreper I");
  assert.equal(bodyLabel("coreper:2", null), "Coreper II");
  assert.equal(bodyLabel("council:comp", "Competitiveness Council"), "Ministerråd");
  assert.equal(bodyLabel(null, "Permanent Representatives Committee"), "Coreper");
  assert.equal(bodyLabel(null, "Arbejdsgruppen vedrørende offentlige indkøb"), "Arbejdsgruppe");
  assert.equal(bodyLabel(null, "Unknown body"), "Møde");
  assert.equal(bodyLabel(null, "Unknown body", false), "Procedurehændelse");
});

test("a file-name label is not a title; its subject is", () => {
  assert.equal(isFileLabel("ST_15727_2026_REV_1 (Provisional agenda)"), true);
  assert.equal(isFileLabel("SWD/2026/591/FINAL"), true);
  assert.equal(isFileLabel("Proposal for a Regulation on public procurement"), false);
  assert.equal(readableTitle("ST_15727_2026_REV_1 (Provisional agenda)"), "Provisional agenda");
  assert.equal(readableTitle("SWD/2026/591/FINAL (Impact assessment)"), "Impact assessment");
  assert.equal(readableTitle("ST_15727_2026_INIT"), "");
  assert.equal(readableTitle("  Note   on   synthetic markets "), "Note on synthetic markets");
});

test("the version number omits the initial version's label", () => {
  assert.equal(versionNumber("ST 15727/2026", "INIT"), "ST 15727/2026");
  assert.equal(versionNumber("ST 15727/2026", "UNSPECIFIED"), "ST 15727/2026");
  assert.equal(versionNumber("ST 15727/2026", null), "ST 15727/2026");
  assert.equal(versionNumber("ST 15727/2026", "REV 1"), "ST 15727/2026 REV 1");
});

test("the timeline's date words count calendar days in Copenhagen", () => {
  assert.equal(relativeDay("2026-12-02", today), "I DAG");
  assert.equal(relativeDay("2026-12-03", today), "I MORGEN");
  assert.equal(relativeDay("2026-12-09", today), "OM 7 DAGE");
  assert.equal(relativeDay("2027-03-29", "2027-03-27"), "OM 2 DAGE");
  assert.equal(shortDate(null), "Dato uafklaret");
  assert.equal(shortDate("2026-12-03"), "3. dec. 2026");
  assert.equal(shortDate("2026-12-03", false), "3. dec.");
  // 23.30 UTC on 2 December is already 3 December in Copenhagen.
  assert.equal(todayIso(new Date("2026-12-02T23:30:00Z")), "2026-12-03");
});

test("an adopted case is one CELLAR calls adopted or whose phase reached Vedtaget", async () => {
  const { isAdopted, derivePhase } = await import("../../web/lib/phase.ts");
  const today = "2026-12-04";
  assert.equal(isAdopted("Vedtaget", null), true);
  assert.equal(isAdopted("Vedtaget", derivePhase({ status: "Vedtaget", events: [], meetings: [], today })), true);
  const pending = derivePhase({ status: "Under behandling", events: [], meetings: [], today });
  assert.equal(isAdopted("Under behandling", pending), false);
  assert.equal(isAdopted("Status uafklaret", null), false);
  assert.equal(isAdopted("Under behandling", { ...pending, index: 4 }), true);
});

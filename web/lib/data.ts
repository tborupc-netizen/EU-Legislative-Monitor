import "server-only";
import { cache } from "react";
import { getClient } from "./server";
import { shared, type Db } from "./corpus";
import { rows, status, todayIso } from "./format";
import { pages } from "./paging";
import { bodiesOf } from "./meeting-blocks";
import { PHASE_EVENTS, bodyFamily, derivePhase } from "./phase";

/**
 * The signed-in user's followed cases. The user's own watches are read on every request, and RLS on
 * monitor_watches decides which rows the session can read. Only the cases' collected data comes
 * from the shared cache (lib/corpus.ts). React's cache() deduplicates within a single request.
 */
export const myCases = cache(async () => {
  const db = await getClient();
  const watches = rows(
    await db
      .from("monitor_watches")
      .select("case_id,active,languages,event_types,label")
      .order("case_id"),
  );
  const ids = watches.map((w) => w.case_id);
  if (!ids.length) return [];
  const cases = new Map(
    (
      await shared("cases", ids.join(), async (corpus) =>
        rows(await corpus.from("monitor_cases").select("*").in("case_id", ids)),
      )
    ).map((c) => [c.case_id, c]),
  );
  return watches.flatMap((w) => {
    const c = cases.get(w.case_id);
    return c ? [{ ...c, ...w }] : [];
  });
});

/** Only the columns needed by the sidebar, start-case check and settings. */
export const caseNames = cache(async () => {
  const db = await getClient();
  return rows(await db.from("monitor_my_cases").select("case_id,short_title,label").order("case_id"));
});

/** Consolidated blocks shared by the heading, phase and active tab of one case request. */
export const caseBlocks = cache((caseId: string) =>
  shared("blocks", caseId, (db) => readBlocks(db, caseId)),
);

export function readBlocks(db: Db, caseId: string) {
  return pages((a, b) =>
    db.from("monitor_meeting_blocks")
      .select("block_id,meeting_date,end_date,timing,has_cancelled,bodies,confidence,meeting_evidence")
      .eq("case_id", caseId)
      .order("meeting_date", { ascending: true, nullsFirst: false })
      .order("block_id")
      .range(a, b),
  );
}

export function phaseEvents(ids: string[]) {
  return shared("events", ids.join(), (db) =>
    pages((a, b) =>
      db.from("monitor_procedure_events")
        .select("case_id,event_id,event_type,event_date")
        .in("case_id", ids)
        .in("event_type", PHASE_EVENTS)
        .order("case_id")
        .order("event_id")
        .range(a, b),
    ),
  );
}

export function phaseFor(
  details: unknown,
  events: Awaited<ReturnType<typeof phaseEvents>>,
  blocks: Pick<Awaited<ReturnType<typeof caseBlocks>>[number], "meeting_date" | "timing" | "confidence" | "bodies">[],
) {
  return derivePhase({
    status: status(details),
    today: todayIso(),
    events,
    meetings: blocks.map((m) => ({
      date: m.meeting_date,
      timing: m.timing,
      confidence: m.confidence,
      families: bodiesOf(m.bodies).map((x) => bodyFamily(x.key, x.name)),
    })),
  });
}

/** The Council phases on the overview, based on the cases' own events and confirmed blocks. */
export async function casePhases(
  cases: { case_id: string | null; details: unknown }[],
) {
  const ids = cases.flatMap((c) => (c.case_id ? [c.case_id] : []));
  if (!ids.length) return new Map();
  const [events, blocks] = await Promise.all([
    phaseEvents(ids),
    shared("confirmed-blocks", ids.join(), (db) =>
      pages((a, b) =>
        db.from("monitor_meeting_blocks")
          .select("case_id,block_id,meeting_date,timing,confidence,bodies,meeting_evidence")
          .in("case_id", ids)
          .eq("confidence", "confirmed")
          .order("case_id")
          .order("meeting_date", { ascending: true, nullsFirst: false })
          .order("block_id")
          .range(a, b),
      ),
    ),
  ]);
  return new Map(cases.flatMap((c) => {
    if (!c.case_id) return [];
    const ownBlocks = blocks.filter((m) => m.case_id === c.case_id);
    return [[c.case_id, {
      phase: phaseFor(c.details, events.filter((e) => e.case_id === c.case_id), ownBlocks),
      next: ownBlocks.find((m) => m.timing === "upcoming_or_today") ?? null,
    }]] as const;
  }));
}

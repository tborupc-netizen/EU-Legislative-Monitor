import "server-only";
import { cache } from "react";
import { getClient } from "./server";
import { rows, status, todayIso } from "./format";
import { pages } from "./paging";
import { bodiesOf } from "./meeting-blocks";
import { PHASE_EVENTS, bodyFamily, derivePhase, type Phase } from "./phase";

/**
 * The signed-in user's followed cases. React's cache() deduplicates the query between the layout
 * and the page of a single request. Nothing is shared between requests or users, and RLS on
 * monitor_watches still decides which rows the user's own session can read.
 */
export const myCases = cache(async () => {
  const db = await getClient();
  return rows(await db.from("monitor_my_cases").select("*").order("case_id"));
});

/**
 * The Council phase of each case (lib/phase.ts): procedure events from EU Law Tracker/CELLAR and
 * the confirmed meeting blocks. A case without evidence has no phase (null), never a guessed one.
 */
export async function casePhases(
  cases: { case_id: string | null; details: unknown }[],
): Promise<Map<string, Phase | null>> {
  const ids = cases.flatMap((c) => (c.case_id ? [c.case_id] : []));
  if (!ids.length) return new Map();
  const db = await getClient();
  const [events, blocks] = await Promise.all([
    pages((a, b) =>
      db
        .from("monitor_procedure_events")
        .select("case_id,event_id,event_type,event_date")
        .in("case_id", ids)
        .in("event_type", PHASE_EVENTS)
        .order("case_id")
        .order("event_id")
        .range(a, b),
    ),
    pages((a, b) =>
      db
        .from("monitor_meeting_blocks")
        .select("case_id,block_id,meeting_date,timing,confidence,bodies")
        .in("case_id", ids)
        .eq("confidence", "confirmed")
        .order("case_id")
        .order("block_id")
        .range(a, b),
    ),
  ]);
  const today = todayIso();
  return new Map(
    cases.flatMap((c) =>
      c.case_id
        ? [
            [
              c.case_id,
              derivePhase({
                status: status(c.details),
                today,
                events: events.filter((e) => e.case_id === c.case_id),
                meetings: blocks
                  .filter((m) => m.case_id === c.case_id)
                  .map((m) => ({
                    date: m.meeting_date,
                    timing: m.timing,
                    confidence: m.confidence,
                    families: bodiesOf(m.bodies).map((x) =>
                      bodyFamily(x.key, x.name),
                    ),
                  })),
              }),
            ] as const,
          ]
        : [],
    ),
  );
}

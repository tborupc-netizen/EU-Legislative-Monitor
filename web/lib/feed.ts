/**
 * The case's document timeline: documents grouped under their meetings, newest first. Pure
 * functions with type-only imports, so tests run in plain Node (tests/web/).
 */
import type { DocumentGroup, MeetingGroupInfo } from "./documents";

type Version = DocumentGroup["versions"][number];

/** Groups of documents without a meeting association; one group per run between two meetings. */
const LOOSE = "uden-moede";
const compareBase = new Intl.Collator("da", { numeric: true }).compare;

export type Row = {
  key: string;
  base: string;
  /** Every version of the document. */
  versions: Version[];
  /** The versions associated with this group's meeting, newest first. */
  linked: Version[];
};
export type FeedGroup = {
  key: string;
  info: MeetingGroupInfo | null;
  rows: Row[];
  /** Newest and oldest document date of a group without a meeting. */
  range?: [string, string];
};

/**
 * The feed, newest first: each document under every meeting one of its versions is associated
 * with. Versions without a meeting are placed by their own document date between the meetings,
 * each run under its own "Uden mødetilknytning" heading. No meeting is inferred from a date: the
 * date only decides the position in the list. A document under a confirmed meeting is not repeated
 * under a probable or possible one.
 */
export function feedOf(
  data: { id: string; versions: Version[] }[],
  blocks: Record<string, MeetingGroupInfo>,
): FeedGroup[] {
  const rows = new Map<string, Row[]>();
  const loose: Row[] = [];
  for (const doc of data) {
    const linked = new Map<string, Version[]>();
    for (const v of doc.versions) {
      const keys = v.meetings.length ? v.meetings.map((m) => m.id) : [LOOSE];
      for (const k of new Set(keys)) {
        const list = linked.get(k);
        if (list) list.push(v);
        else linked.set(k, [v]);
      }
    }
    for (const [k, list] of linked) {
      if (k !== LOOSE && !blocks[k]) continue;
      const row = {
        key: k + "|" + doc.id,
        base: doc.id,
        versions: doc.versions,
        linked: list,
      };
      if (k === LOOSE) loose.push(row);
      else {
        const list = rows.get(k);
        if (list) list.push(row);
        else rows.set(k, [row]);
      }
    }
  }
  // A document already under a confirmed meeting is not repeated under a probable or possible one:
  // its other versions are shown under the confirmed meeting ("x versioner"). The weaker association
  // stays on the meeting tab and in the document's details.
  const confirmed = new Set(
    [...rows]
      .filter(([k]) => blocks[k].confidence === "confirmed")
      .flatMap(([, list]) => list.map((r) => r.base)),
  );
  for (const [k, list] of rows) {
    if (blocks[k].confidence === "confirmed") continue;
    const kept = list.filter((r) => !confirmed.has(r.base));
    if (kept.length) rows.set(k, kept);
    else rows.delete(k);
  }
  const newestFirst = (a: Row, b: Row) =>
    b.linked[0].date.localeCompare(a.linked[0].date) ||
    compareBase(b.base, a.base);
  const meetings = [...rows.keys()].sort((a, b) => {
    const x = blocks[a].date ?? "",
      y = blocks[b].date ?? "";
    if (!x !== !y) return x ? -1 : 1;
    return y.localeCompare(x) || a.localeCompare(b);
  });
  loose.sort(newestFirst);
  const feed: FeedGroup[] = [];
  let i = 0;
  // The documents without a meeting dated after `date` (all remaining ones for null). A document
  // dated on a meeting's day comes after that meeting.
  function looseUntil(date: string | null) {
    const run: Row[] = [];
    while (
      i < loose.length &&
      (date === null || loose[i].linked[0].date.slice(0, 10) > date)
    )
      run.push(loose[i++]);
    if (run.length)
      feed.push({
        key: LOOSE + "|" + run[0].base,
        info: null,
        rows: run,
        range: [run[0].linked[0].date, run.at(-1)!.linked[0].date],
      });
  }
  for (const k of meetings) {
    // Undated meetings come last; every dated document goes before them.
    looseUntil(blocks[k].date ?? "");
    feed.push({ key: k, info: blocks[k], rows: rows.get(k)!.sort(newestFirst) });
  }
  looseUntil(null);
  return feed;
}

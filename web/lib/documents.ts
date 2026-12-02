import "server-only";
import { sourceLink } from "@/lib/document-labels";
import { parseHeader, type Header } from "@/lib/present";
import { getClient } from "@/lib/server";
import { recentSince } from "@/lib/format";
import { byIds, pages } from "@/lib/paging";
import { blockLabel, bodiesOf } from "@/lib/meeting-blocks";

/** Reads that only enrich the view. A missing view (migration not yet installed) is not fatal. */
async function optional<T>(read: () => Promise<T[]>): Promise<T[]> {
  try {
    return await read();
  } catch {
    return [];
  }
}

const NEW_EVENTS = [
  "new_document",
  "new_version",
  "new_revision",
  "new_addendum",
  "new_corrigendum",
];

export async function documentGroups(caseId: string) {
  const db = await getClient();
  const since = recentSince();
  const [versions, links, meetings, recent] = await Promise.all([
    pages((a, b) =>
      db
        .from("monitor_versions")
        .select(
          "base_id,version_id,version_label,title,series,category,access,document_date,subject_label",
        )
        .eq("case_id", caseId)
        .order("version_id")
        .range(a, b),
    ),
    // Meeting dates come from the consolidated blocks: one entry per case and date.
    pages((a, b) =>
      db
        .from("monitor_meeting_block_documents")
        .select("version_id,block_id")
        .eq("case_id", caseId)
        .order("version_id")
        .order("block_id")
        .range(a, b),
    ),
    pages((a, b) =>
      db
        .from("monitor_meeting_blocks")
        .select("block_id,meeting_date,bodies,confidence")
        .eq("case_id", caseId)
        .order("block_id")
        .range(a, b),
    ),
    optional(() =>
      pages((a, b) =>
        db
          .from("monitor_recent_changes")
          .select("subject_key")
          .eq("case_id", caseId)
          .in("event_type", NEW_EVENTS)
          .gte("observed", since)
          .order("source_row")
          .range(a, b),
      ),
    ),
  ]);
  const ids = versions.flatMap((v) => (v.version_id ? [v.version_id] : []));
  const [editions, firstPages] = await Promise.all([
    byIds(ids, (keys) =>
      pages((a, b) =>
        db
          .from("monitor_editions")
          .select(
            "version_id,language,index_status,component,has_published_file,url,release_kind",
          )
          .in("version_id", keys)
          .order("version_id")
          .order("language")
          .order("component")
          .range(a, b),
      ),
    ),
    optional(() =>
      byIds(ids, (keys) =>
        pages((a, b) =>
          db
            .from("monitor_first_pages")
            .select("version_id,language,component,body")
            .in("version_id", keys)
            .order("version_id")
            .order("language")
            .order("component")
            .range(a, b),
        ),
      ),
    ),
  ]);
  const meetingInfo = new Map(
    meetings.map((m) => [
      m.block_id,
      {
        date: m.meeting_date ?? "",
        body: blockLabel(bodiesOf(m.bodies)),
        confidence: m.confidence ?? "possible",
      },
    ]),
  );
  const fresh = new Set(recent.map((r) => r.subject_key));
  // English first, then Danish; the main component before annexes.
  const headers = new Map<string, Header>();
  for (const p of [...firstPages].sort(
    (a, b) =>
      Number(a.language !== "en") - Number(b.language !== "en") ||
      String(a.component).localeCompare(String(b.component)),
  )) {
    if (!p.version_id || headers.has(p.version_id)) continue;
    const parsed = parseHeader(p.body);
    if (parsed.subject || parsed.from || parsed.kind)
      headers.set(p.version_id, parsed);
  }
  const rows = versions.flatMap((v) =>
    v.version_id && v.base_id
      ? [
          {
            id: v.version_id,
            base: v.base_id,
            label: v.version_label ?? v.version_id,
            title: v.title ?? "",
            subject: v.subject_label ?? null,
            header: headers.get(v.version_id) ?? null,
            type: v.series ?? "",
            category: v.category ?? "",
            date: v.document_date ?? "",
            access: String(v.access ?? "unknown"),
            isNew: fresh.has(v.version_id) || fresh.has(v.base_id),
            languages: [
              ...new Set(
                editions
                  .filter((e) => e.version_id === v.version_id && e.language)
                  .map((e) => e.language!),
              ),
            ].sort(),
            releases: editions.flatMap((e) => {
              if (
                e.version_id !== v.version_id ||
                !e.has_published_file ||
                !(e.language === "da" || e.language === "en")
              )
                return [];
              const url = sourceLink(e.url);
              return url
                ? [
                    {
                      language: e.language,
                      component: e.component,
                      kind: e.release_kind,
                      url,
                    },
                  ]
                : [];
            }),
            meetings: [
              ...new Set(
                links
                  .filter((m) => m.version_id === v.version_id && m.block_id)
                  .map((m) => m.block_id!),
              ),
            ].flatMap((id) => {
              const m = meetingInfo.get(id);
              return m ? [{ id, ...m }] : [];
            }),
          },
        ]
      : [],
  );
  const groups = new Map<string, typeof rows>();
  for (const v of rows) {
    if (!groups.has(v.base)) groups.set(v.base, []);
    groups.get(v.base)!.push(v);
  }
  return Array.from(groups, ([id, versions]) => ({
    id,
    versions: versions.sort(
      (a, b) =>
        b.date.localeCompare(a.date) ||
        b.label.localeCompare(a.label, "da", { numeric: true }),
    ),
  }));
}

export async function readDocument(baseId: string) {
  const db = await getClient();
  const versions = await pages((a, b) =>
    db
      .from("monitor_versions")
      .select("*")
      .eq("base_id", baseId)
      .order("version_id")
      .order("case_id")
      .range(a, b),
  );
  const ids = [
    ...new Set(versions.flatMap((v) => (v.version_id ? [v.version_id] : []))),
  ];
  const [editions, relations, meetings, proof, canReview] = await Promise.all([
    byIds(ids, (keys) =>
      pages((a, b) =>
        db
          .from("monitor_editions")
          .select("*")
          .in("version_id", keys)
          .order("edition_id")
          .order("file_id")
          .range(a, b),
      ),
    ),
    byIds(ids, (keys) =>
      pages((a, b) =>
        db
          .from("monitor_relations")
          .select("*")
          .in("version_id", keys)
          .order("relation_id")
          .range(a, b),
      ),
    ),
    byIds(ids, (keys) =>
      pages((a, b) =>
        db
          .from("monitor_meeting_block_documents")
          .select("case_id,block_id,version_id,document_confidence,meeting_ids")
          .in("version_id", keys)
          .order("case_id")
          .order("block_id")
          .order("version_id")
          .range(a, b),
      ),
    ),
    byIds(ids, (keys) =>
      pages((a, b) =>
        db
          .from("monitor_relation_evidence")
          .select("*")
          .in("version_id", keys)
          .order("relation_id")
          .order("source")
          .order("url")
          .order("locator")
          .order("observed")
          .range(a, b),
      ),
    ),
    db.rpc("monitor_can_review"),
  ]);
  const entityKeys = [
    ...new Set([
      ...ids,
      ...editions.flatMap((e) =>
        [e.edition_id, e.file_id].filter((s): s is string => Boolean(s)),
      ),
    ]),
  ];
  const [sources, meetingDetails] = await Promise.all([
    byIds(entityKeys, (keys) =>
      pages((a, b) =>
        db
          .from("monitor_evidence")
          .select("entity_key,source,url,locator,observed,basis")
          .in("entity_key", keys)
          .order("entity_key")
          .order("source")
          .order("url")
          .order("locator")
          .order("observed")
          .range(a, b),
      ),
    ),
    byIds(
      [...new Set(meetings.flatMap((m) => (m.block_id ? [m.block_id] : [])))],
      (keys) =>
        pages((a, b) =>
          db
            .from("monitor_meeting_blocks")
            .select("case_id,block_id,meeting_date,end_date,confidence,timing,bodies")
            .in("block_id", keys)
            .order("block_id")
            .range(a, b),
        ),
    ),
  ]);
  return {
    versions,
    editions,
    relations,
    meetings,
    meetingDetails,
    sources,
    proof,
    canReview: canReview.data === true,
  };
}
export type DocumentGroup = Awaited<ReturnType<typeof documentGroups>>[number];
export type DocumentDetails = Awaited<ReturnType<typeof readDocument>>;

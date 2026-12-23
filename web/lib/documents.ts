import "server-only";
import {
  austrianFiles as austrianFilesOf,
  evidenceLink,
  sourceLink,
  translateSubject,
} from "@/lib/document-labels";
import { parseHeader, type Header, isFileLabel, readableTitle, senderFromTitle, topicOf } from "@/lib/present";
import { noticeTitle } from "@/lib/body-names";
import { getClient } from "@/lib/server";
import { readBlocks } from "@/lib/data";
import { shared, type Db } from "@/lib/corpus";
import { byIds, pages } from "@/lib/paging";
import {
  blockAgenda,
  blockHeading,
  blockLabel,
  bodiesOf,
  knownBodyNames,
} from "@/lib/meeting-blocks";

/**
 * Reads that only enrich the view. A missing view (migration not yet installed) is not fatal, but
 * the incomplete result is not kept in the shared cache.
 */
async function optional<T>(read: () => Promise<T[]>, skip: () => void): Promise<T[]> {
  try {
    return await read();
  } catch {
    skip();
    return [];
  }
}

type DescriptionVersion = { label: string; title: string; subject: string | null; header: Header | null };

/** What the reader needs to identify a document at a glance. Derived values are marked as such. */
function describe(group: { id: string; versions: DescriptionVersion[] }) {
  // The main text (INIT or REV) names the document; addenda and corrigenda come after it.
  const main = [
    ...group.versions.filter((v) => !/\b(ADD|COR)\b/.test(v.label)),
    ...group.versions,
  ];
  const header = main.find((v) => v.header)?.header ?? null;
  const raw = header?.subject || main.find((v) => v.title)?.title || "";
  const subject = translateSubject(
    group.versions.find((v) => v.subject)?.subject ?? null,
  );
  // A meeting notice names its body and file, followed by date, time and venue.
  const notice = noticeTitle(raw);
  const short = notice ?? readableTitle(raw);
  // Without any title the formatted number stands in; never the file name.
  const title =
    short ||
    (raw && !isFileLabel(raw) ? "Forslagets tekst" : "") ||
    subject ||
    group.id;
  const topic = notice
    ? "Mødeindkaldelse"
    : (topicOf(short) ?? topicOf(subject) ?? header?.kind ?? topicOf(raw));
  const from = header?.from ?? senderFromTitle(short);
  return {
    title,
    fullTitle: raw,
    topic,
    from,
    fromDerived: !header?.from && Boolean(from),
    to: header?.to ?? null,
  };
}

/** The case's document index, the same for every signed-in user (lib/corpus.ts). */
export function documentGroups(caseId: string) {
  return shared("documents", caseId, (db, skip) => readGroups(db, caseId, skip));
}

async function readGroups(db: Db, caseId: string, skip: () => void) {
  const [versions, links, meetings, editions, firstPages] = await Promise.all([
    pages((a, b) =>
      db
        .from("monitor_versions")
        .select(
          "base_id,version_id,version_label,title,series,access,document_date,subject_label,markings",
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
    readBlocks(db, caseId),
    pages((a, b) =>
      db
        .from("monitor_case_editions")
        .select(
          "version_id,language,component,url,release_kind",
        )
        .eq("case_id", caseId)
        .eq("has_published_file", true)
        .order("version_id")
        .order("language")
        .order("component")
        .range(a, b),
    ),
    optional(() =>
      pages((a, b) =>
        db
          .from("monitor_case_first_pages")
          .select("version_id,language,component,body")
          .eq("case_id", caseId)
          .order("version_id")
          .order("language")
          .order("component")
          .range(a, b),
      ),
      skip,
    ),
  ]);
  // English working party names learned from the case's own agendas (lib/body-names.ts).
  const known = knownBodyNames(meetings.map((m) => m.bodies));
  // The Austrian EU database's item page of a public version without an official file: the source
  // shows the file there (lib/document-labels.ts evidenceLink accepts only those item pages).
  const publishedVersions = new Set(editions.map((e) => e.version_id));
  const unlinkedPublic = versions.flatMap((v) =>
    v.version_id && v.access === "public" && !publishedVersions.has(v.version_id)
      ? [v.version_id]
      : [],
  );
  const [sourcePages, sourceFiles] = await Promise.all([
    optional(() => byIds(unlinkedPublic, (keys) =>
      pages((a, b) => db.from("monitor_evidence")
        .select("entity_key,url")
        .in("entity_key", keys)
        .eq("source", "parlament_at")
        .order("entity_key")
        .order("url")
        .range(a, b)),
    ), skip),
    optional(() => byIds(unlinkedPublic.flatMap((id) => [id + "@en", id]), (keys) =>
      pages((a, b) => db.from("monitor_source_files")
        .select("version_id,language,url")
        .in("entity_key", keys)
        .order("entity_key")
        .order("language")
        .order("url")
        .range(a, b)),
    ), skip),
  ]);
  const austrianPages = new Map<string, string>();
  for (const e of sourcePages) {
    const url = evidenceLink(e.url);
    if (e.entity_key && url && !austrianPages.has(e.entity_key))
      austrianPages.set(e.entity_key, url);
  }
  const austrianFiles = austrianFilesOf(sourceFiles);
  const meetingInfo = new Map(
    meetings.map((m) => [
      m.block_id,
      {
        date: m.meeting_date ?? "",
        body: blockLabel(bodiesOf(m.bodies, known)),
        confidence: m.confidence ?? "possible",
      },
    ]),
  );
  // The heading of each meeting block, for the document feed's groups.
  const blocks: Record<string, MeetingGroupInfo> = {};
  for (const m of meetings) {
    if (!m.block_id) continue;
    const bodies = bodiesOf(m.bodies, known);
    blocks[m.block_id] = {
      id: m.block_id,
      date: m.meeting_date,
      endDate: m.end_date,
      timing: m.timing ?? "undated",
      confidence: m.confidence ?? "possible",
      cancelled: m.has_cancelled === true,
      ...blockHeading(bodies),
      agenda: blockAgenda(bodies),
    };
  }
  // Lookups by version, so thousands of versions are grouped in linear time.
  const editionsOf = new Map<string, typeof editions>();
  for (const e of editions) {
    if (!e.version_id) continue;
    const list = editionsOf.get(e.version_id) ?? [];
    list.push(e);
    editionsOf.set(e.version_id, list);
  }
  const linksOf = new Map<string, string[]>();
  for (const m of links) {
    if (!m.version_id || !m.block_id) continue;
    const list = linksOf.get(m.version_id) ?? [];
    list.push(m.block_id);
    linksOf.set(m.version_id, list);
  }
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
            date: v.document_date ?? "",
            access: String(v.access ?? "unknown"),
            // Only for a public version without an official file (see austrianPages).
            sourcePage: austrianPages.get(v.version_id) ?? null,
            // The English or multilingual PDF in the Austrian EU database, linked only (see austrianFiles).
            sourceFile: austrianFiles.get(v.version_id) ?? null,
            // Council distribution marking (LIMITE), shown apart from the access status.
            markings: v.markings ?? [],
            releases: (editionsOf.get(v.version_id) ?? []).flatMap((e) => {
              if (e.language !== "da" && e.language !== "en") return [];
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
              ...new Set(linksOf.get(v.version_id) ?? []),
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
  return {
    blocks,
    groups: Array.from(groups, ([id, versions]) => {
      versions.sort((a, b) => b.date.localeCompare(a.date) ||
        b.label.localeCompare(a.label, "da", { numeric: true }));
      const description = describe({ id, versions });
      return {
        id,
        description,
        versions: versions.map(({ id, label, type, date, access, sourcePage, sourceFile, markings, releases, meetings }) =>
          ({ id, label, type, date, access, sourcePage, sourceFile, markings, releases, meetings })),
      };
    }),
  };
}

/** A meeting block as a group heading in the document feed. */
export type MeetingGroupInfo = {
  id: string;
  date: string | null;
  endDate: string | null;
  timing: string;
  confidence: string;
  cancelled: boolean;
  kind: string;
  forum: string;
  agenda: string[];
};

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
export type DocumentGroup = Awaited<
  ReturnType<typeof documentGroups>
>["groups"][number];
export type DocumentDetails = Awaited<ReturnType<typeof readDocument>>;

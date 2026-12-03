/**
 * Phase 6E meeting blocks: one block per case and calendar date (database views
 * monitor_meeting_blocks and monitor_meeting_block_documents). Every part of the app reads blocks
 * through these helpers, so no component has its own duplicate rule. The source registrations and
 * their confidence stay inside each block.
 */
import type { Json } from "@/lib/database.types";
import { bodyLabel } from "@/lib/phase";
import {
  austrianCode,
  englishBodyName,
  englishNamesByCode,
  isGermanBody,
  readableEnglishBody,
} from "@/lib/body-names";

export type Confidence = "confirmed" | "probable" | "possible";

export type Registration = {
  meeting_id: string;
  body: string | null;
  confidence: Confidence;
  status: string | null;
  kind: "meeting" | "procedure_event";
  sources: string[];
  source_url: string | null;
  meeting_number: string | null;
  title: string | null;
  event_id: string | null;
  end_date: string | null;
  moved_from: string[];
  agenda: string[];
};

export type BlockBody = {
  key: string;
  name: string | null;
  confidence: Confidence;
  cancelled: boolean;
  meeting_evidence: boolean;
  end_date: string | null;
  registrations: Registration[];
};

const levels = new Set(["confirmed", "probable", "possible"]);

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((s): s is string => typeof s === "string")
    : [];
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

/**
 * The displayed name of a body: English as the Council writes it. A German name from the Austrian
 * EU database gives way to an English registration of the same body, then to the English name of
 * the same working party from one of the case's agendas (`known`, by Austrian code), and only then
 * to a translation. The registrations keep the names as collected.
 */
function displayName(
  raw: string | null,
  registrations: Registration[],
  known?: Map<string, string>,
) {
  if (!raw) return null;
  if (!isGermanBody(raw)) return readableEnglishBody(raw);
  const english = registrations.find(
    (r) => r.body && !isGermanBody(r.body) && !isGenericBody(r.body),
  );
  if (english) return readableEnglishBody(english.body!);
  for (const r of registrations) {
    const code = austrianCode(r.meeting_id);
    const name = code ? known?.get(code) : undefined;
    if (name) return name;
  }
  return englishBodyName(raw);
}

/** English working party names by Austrian code, from all blocks of a case (see displayName). */
export function knownBodyNames(values: (Json | unknown)[]) {
  return englishNamesByCode(
    values.flatMap((v) => bodiesOf(v).flatMap((b) => b.registrations)),
  );
}

/** The bodies of a block from the view's JSON, defensively: unknown shapes are dropped. */
export function bodiesOf(
  value: Json | unknown,
  known?: Map<string, string>,
): BlockBody[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((b) => {
    if (!b || typeof b !== "object") return [];
    const o = b as Record<string, unknown>;
    const confidence = levels.has(String(o.confidence))
      ? (o.confidence as Confidence)
      : "possible";
    const registrations = Array.isArray(o.registrations)
      ? o.registrations.flatMap((r) => {
          if (!r || typeof r !== "object") return [];
          const x = r as Record<string, unknown>;
          return [
            {
              meeting_id: String(x.meeting_id ?? ""),
              body: text(x.body),
              confidence: levels.has(String(x.confidence))
                ? (x.confidence as Confidence)
                : "possible",
              status: text(x.status),
              kind:
                x.kind === "procedure_event" ? "procedure_event" : "meeting",
              sources: strings(x.sources),
              source_url: text(x.source_url),
              meeting_number: text(x.meeting_number),
              title: text(x.title),
              event_id: text(x.event_id),
              end_date: text(x.end_date),
              moved_from: strings(x.moved_from),
              agenda: strings(x.agenda),
            } satisfies Registration,
          ];
        })
      : [];
    return [
      {
        key: String(o.key ?? ""),
        // Displayed in English; the registrations keep the name as collected.
        name: displayName(text(o.name), registrations, known),
        confidence,
        cancelled: o.cancelled === true,
        meeting_evidence: o.meeting_evidence === true,
        end_date: text(o.end_date),
        registrations,
      },
    ];
  });
}

/** Body names of a block, strongest first, for compact lists. */
export function blockLabel(bodies: BlockBody[]) {
  const names = [
    ...new Set(bodies.map((b) => b.name).filter((n): n is string => !!n)),
  ];
  return names.join(" · ");
}

/** The agenda headings of all registrations of a block, without repeats. */
export function blockAgenda(bodies: BlockBody[]) {
  return [
    ...new Set(bodies.flatMap((b) => b.registrations.flatMap((r) => r.agenda))),
  ];
}

/** A summary of the next meeting in the shape the case header and case cards use. */
export function nextMeeting(
  block: { meeting_date: string | null; bodies: Json | null; meeting_evidence: boolean | null } | null,
) {
  if (!block) return null;
  const bodies = bodiesOf(block.bodies);
  return {
    meeting_date: block.meeting_date,
    body: blockLabel(bodies) || null,
    title: null,
    // A block that only rests on procedure events is shown as such, never as a physical meeting.
    event_id: block.meeting_evidence ? null : "procedure_event",
  };
}

/** A generic name ("Working party", "Council", "Coreper I") says no more than the kind itself. */
export function isGenericBody(name: string) {
  return /^(working party|wp|council|rat|gruppe|arbeitsgruppe|coreper( ?(i|ii|1|2))?)$/i.test(
    name.trim(),
  );
}

/**
 * The heading of a block: the kind of body ("Arbejdsgruppe", "Coreper I", "Ministerråd") and the
 * forum named by the source ("Working Party on Public Procurement"). Several bodies on one date are
 * listed together.
 */
export function blockHeading(bodies: BlockBody[]) {
  const kinds = [
    ...new Set(bodies.map((b) => bodyLabel(b.key, b.name, b.meeting_evidence))),
  ];
  const forums = [
    ...new Set(
      bodies
        .map((b) => b.name?.trim())
        .filter((n): n is string => !!n && !isGenericBody(n)),
    ),
  ];
  return { kind: kinds.join(" · ") || "Møde", forum: forums.join(" · ") };
}

/** The base document of a version key: "ST 15648/2026 REV 1" -> "ST 15648/2026". */
export function baseOf(key: string) {
  return key.match(/^[A-Z][A-Z-]* \d+\/\d{4}/)?.[0] ?? key;
}

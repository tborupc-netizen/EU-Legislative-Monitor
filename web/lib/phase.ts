/**
 * The Council phase of a case, from source data only: EU Law Tracker/CELLAR procedure events, the
 * case's CELLAR status and confirmed meeting blocks. Nothing here is a guess: a phase is reached only
 * when an event or a held, confirmed meeting documents it. Without any evidence the phase is unknown
 * (null) and the UI hides the phase bar. Pure functions without imports, so tests run in plain Node.
 */

export const PHASES = [
  "Fremsat",
  "Arbejdsgruppe",
  "Coreper/Rådet",
  "Trilog",
  "Vedtaget",
] as const;

/** Procedure event codes (EU Law Tracker and CELLAR) and the phase they document. */
const EVENT_PHASE: Record<string, number> = {
  ADP_PROPLEG_byCOM: 0,
  DELIB_WP_byCONSIL: 1,
  DELIB_COREPER_byCONSIL: 2,
  DELIB_byCONSIL: 2,
  DIS_byCONSIL: 2,
  NGT_INST_byEP_CONSIL_COM: 3,
  ENDORSE_AGRPROV_COREPER_byCONSIL: 3,
  APR_AGRPROV_CONSIL_byEP_CMT: 3,
  APR_R1_byCONSIL: 4,
  SIGN_byEP_CONSIL: 4,
  PUB_OJ: 4,
};

/** The event codes above, for reading only the relevant procedure events. */
export const PHASE_EVENTS = Object.keys(EVENT_PHASE);

export type BodyFamily = "wp" | "coreper" | "council" | "other";

/**
 * The kind of Council body. The meeting blocks carry a normalized key ("wp:…", "coreper:1",
 * "council:…"); the name is the fallback for other or missing keys.
 */
export function bodyFamily(
  key: string | null | undefined,
  name?: string | null,
): BodyFamily {
  const k = (key ?? "").split(":")[0];
  if (k === "wp" || k === "coreper" || k === "council") return k;
  const n = (name ?? "").toLowerCase();
  if (/coreper|permanent representatives|faste repræsentanter|ständigen vertreter/.test(n))
    return "coreper";
  if (/working party|\bwp\b|attach|arbejdsgruppe|gruppe/.test(n)) return "wp";
  if (/council|rådet|rådsmøde|\brat\b/.test(n)) return "council";
  return "other";
}

/** A short Danish label for a body in a meeting header: "Arbejdsgruppe", "Coreper I", "Ministerråd". */
export function bodyLabel(
  key: string | null | undefined,
  name?: string | null,
  meetingEvidence = true,
) {
  const family = bodyFamily(key, name);
  if (family === "coreper") {
    const part = (key ?? "").split(":")[1];
    return part === "1" ? "Coreper I" : part === "2" ? "Coreper II" : "Coreper";
  }
  if (family === "wp") return "Arbejdsgruppe";
  if (family === "council") return "Ministerråd";
  return meetingEvidence ? "Møde" : "Procedurehændelse";
}

export type PhaseEvent = {
  event_type: string | null;
  event_date: string | null;
};
export type PhaseMeeting = {
  date: string | null;
  /** monitor_meeting_blocks.timing: past, upcoming_or_today, cancelled or undated. */
  timing: string | null;
  confidence: string | null;
  families: BodyFamily[];
};
export type PhaseStep = {
  label: (typeof PHASES)[number];
  state: "done" | "current" | "upcoming";
  /** First documented date of the phase (ISO date), when a source gives one. */
  since: string | null;
  /** First confirmed upcoming meeting of the phase, for phases not reached yet. */
  planned: string | null;
};
export type Phase = { index: number; label: string; steps: PhaseStep[] };

function earliest(a: string | null, b: string | null) {
  if (!a) return b;
  if (!b) return a;
  return a < b ? a : b;
}

function meetingPhase(families: BodyFamily[]) {
  if (families.includes("coreper") || families.includes("council")) return 2;
  if (families.includes("wp")) return 1;
  return -1;
}

/**
 * The phase reached and the five steps. `status` is the case's CELLAR status label
 * ("Vedtaget", "Under behandling" or another value); `today` is the ISO date in Copenhagen.
 * Sources also list scheduled events: an event after today is planned, not reached, and an event
 * without a date documents nothing.
 */
/**
 * The case is adopted: CELLAR says so, or the phase reached is "Vedtaget" (an adoption event).
 * The case page then reminds a follower that the case can be closed.
 */
export function isAdopted(status: string, phase: Phase | null) {
  return status === "Vedtaget" || phase?.index === 4;
}

export function derivePhase({
  status,
  events,
  meetings,
  today,
}: {
  status: string;
  events: PhaseEvent[];
  meetings: PhaseMeeting[];
  today: string;
}): Phase | null {
  const since: (string | null)[] = PHASES.map(() => null);
  const planned: (string | null)[] = PHASES.map(() => null);
  const reached = PHASES.map(() => false);
  for (const e of events) {
    const i = EVENT_PHASE[e.event_type ?? ""];
    if (i === undefined || !e.event_date) continue;
    if (e.event_date > today) {
      planned[i] = earliest(planned[i], e.event_date);
      continue;
    }
    reached[i] = true;
    since[i] = earliest(since[i], e.event_date);
  }
  for (const m of meetings) {
    if (m.confidence !== "confirmed") continue;
    const i = meetingPhase(m.families);
    if (i < 0) continue;
    if (m.timing === "past") {
      reached[i] = true;
      since[i] = earliest(since[i], m.date);
    } else if (m.timing === "upcoming_or_today") {
      planned[i] = earliest(planned[i], m.date);
    }
  }
  if (status === "Vedtaget") reached[4] = true;
  let index = reached.lastIndexOf(true);
  // A pending proposal without any documented Council treatment is still at the proposal stage.
  if (index < 0 && status === "Under behandling") index = 0;
  if (index < 0) return null;
  const adopted = index === 4;
  return {
    index,
    label: PHASES[index],
    steps: PHASES.map((label, i) => ({
      label,
      state:
        i < index || adopted ? "done" : i === index ? "current" : "upcoming",
      since: since[i],
      planned: i > index ? planned[i] : null,
    })),
  };
}

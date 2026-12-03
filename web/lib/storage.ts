/**
 * Storage overview: the database against the plan's limit, by area, and a rough estimate per case.
 * Input is public.monitor_storage_usage() (sizes only).
 */

export type UsageRow = {
  schema_name: string | null;
  table_name: string | null;
  bytes: number | null;
};

export const MB = 1024 * 1024;
/** The collector refuses a checkpoint above this size (scripts/backend/checkpoints.py MAX_CHECKPOINT). */
export const CHECKPOINT_LIMIT = 512 * MB;
/** Stored checkpoints (scripts/backend/checkpoints.py KEEP). */
export const KEPT_CHECKPOINTS = 7;
/** Supabase's free plan: 500 MB database. Override with MONITOR_STORAGE_LIMIT_MB for another plan. */
export const DEFAULT_LIMIT_MB = 500;

export type Area = {
  key: string;
  label: string;
  bytes: number;
  perCase: boolean;
};

const areas: { key: string; label: string; perCase: boolean; match: RegExp }[] =
  [
    {
      key: "text",
      label: "Dokumenttekst og søgeindeks",
      perCase: true,
      match: /^monitor\.(text_page|search_metadata)$/,
    },
    {
      key: "checkpoints",
      label: `Gemt indsamlingshistorik (${KEPT_CHECKPOINTS} kopier)`,
      perCase: true,
      match: /^monitor\.(collector_checkpoint|collector_lineage)$/,
    },
    {
      key: "evidence",
      label: "Kildebelæg",
      perCase: true,
      match:
        /^monitor\.(source_observation|access_observation|relation_review)$/,
    },
    {
      key: "documents",
      label: "Dokumenter, møder og relationer",
      perCase: true,
      match:
        /^monitor\.(document|version|edition|release_file|meeting|council_body|relation|procedure_event|milestone|legislative_case|case_identifier|collection_config|collection_queue|case_activation|case_closure)$/,
    },
    {
      key: "rss",
      label: "RSS-arkiv (fælles for alle sager)",
      perCase: false,
      match: /^monitor\.(rss_|feed_)/,
    },
    {
      key: "logs",
      label: "Kørsler, kontrol og ændringslog",
      perCase: true,
      match:
        /^monitor\.(source_check|collection_run|change_event|production_run|import_receipt|notification|notification_item|operational_alert)$/,
    },
  ];

/** The database total, the app's tables grouped by area, and the rest (Supabase's own schemas). */
export function summarize(rows: UsageRow[]) {
  const total =
    rows.find((r) => r.schema_name === null && r.table_name === "database")
      ?.bytes ?? 0;
  const checkpointRaw =
    rows.find((r) => r.schema_name === "checkpoint" && r.table_name === "raw")
      ?.bytes ?? null;
  const checkpointCompressed =
    rows.find(
      (r) => r.schema_name === "checkpoint" && r.table_name === "compressed",
    )?.bytes ?? null;
  const sums = new Map<string, number>();
  let app = 0;
  for (const r of rows) {
    if (r.schema_name !== "monitor" && r.schema_name !== "public") continue;
    const name = r.schema_name + "." + r.table_name;
    const bytes = r.bytes ?? 0;
    app += bytes;
    const area = areas.find((a) => a.match.test(name))?.key ?? "other";
    sums.set(area, (sums.get(area) ?? 0) + bytes);
  }
  const list: Area[] = [
    ...areas.map((a) => ({
      key: a.key,
      label: a.label,
      bytes: sums.get(a.key) ?? 0,
      perCase: a.perCase,
    })),
    {
      key: "other",
      label: "Øvrige tabeller i appen",
      bytes: sums.get("other") ?? 0,
      perCase: true,
    },
    {
      key: "system",
      label: "Supabase og systemtabeller",
      bytes: Math.max(0, total - app),
      perCase: false,
    },
  ];
  return {
    total,
    areas: list.filter((a) => a.bytes > 0),
    checkpointRaw,
    checkpointCompressed,
  };
}

/**
 * A rough estimate: the areas that grow with the cases, divided by the number of cases, added to the
 * shared areas. Cases differ a lot in size, and every case keeps growing while it is followed.
 */
export function estimate(
  summary: ReturnType<typeof summarize>,
  cases: number,
  limitBytes: number,
) {
  const perCaseTotal = summary.areas
    .filter((a) => a.perCase)
    .reduce((n, a) => n + a.bytes, 0);
  const fixed = summary.total - perCaseTotal;
  const perCase = cases > 0 ? perCaseTotal / cases : null;
  const at = (n: number) => (perCase === null ? null : fixed + perCase * n);
  const capacity =
    perCase && perCase > 0
      ? Math.max(0, Math.floor((limitBytes - fixed) / perCase))
      : null;
  return { perCase, fixed, at, capacity };
}

export function limitBytes(env: string | undefined) {
  const n = Number(env);
  return (Number.isFinite(n) && n > 0 ? n : DEFAULT_LIMIT_MB) * MB;
}

/** "12,3 MB" in Danish notation. */
export function mb(bytes: number | null) {
  if (bytes === null) return "—";
  const value = bytes / MB;
  return (
    new Intl.NumberFormat("da-DK", {
      maximumFractionDigits: value < 10 ? 1 : 0,
    }).format(value) + " MB"
  );
}

export function percent(part: number, whole: number) {
  return whole > 0 ? Math.min(100, (part / whole) * 100) : 0;
}

/** The bar's level: under 70 % fine, from 70 % warning, from 90 % critical. */
export function level(p: number) {
  return p >= 90 ? "critical" : p >= 70 ? "warning" : "ok";
}

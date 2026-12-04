import { getClient } from "@/lib/server";
import {
  CHECKPOINT_LIMIT,
  KEPT_CHECKPOINTS,
  estimate,
  level,
  limitBytes,
  mb,
  percent,
  summarize,
  type UsageRow,
} from "@/lib/storage";
import { Progress } from "@/components/ui/progress";

const barColor = {
  ok: "",
  warning: "[&>[data-slot=progress-indicator]]:bg-amber-500",
  critical: "[&>[data-slot=progress-indicator]]:bg-destructive",
};

function Meter({
  label,
  used,
  limit,
  note,
}: {
  label: string;
  used: number;
  limit: number;
  note: string;
}) {
  const p = percent(used, limit);
  const id = "meter-" + label.replace(/\W+/g, "-").toLowerCase();
  return (
    <div className="grid gap-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span id={id} className="font-medium">
          {label}
        </span>
        <span className="tabular-nums">
          {mb(used)} af {mb(limit)} ({Math.round(p)} %)
        </span>
      </div>
      <Progress value={p} aria-labelledby={id} className={barColor[level(p)]} />
      <p className="text-xs subtle">{note}</p>
    </div>
  );
}

/** The storage overview in Indstillinger: database and checkpoint against their limits. */
export async function Storage() {
  const db = await getClient();
  const [usage, cases] = await Promise.all([
    db.rpc("monitor_storage_usage"),
    db.from("monitor_cases").select("case_id", { count: "exact", head: true }),
  ]);
  if (usage.error)
    return (
      <p className="px-5 py-4 text-sm subtle">
        Lagerpladsen kunne ikke opgøres. Databasen mangler måske den nyeste
        migration.
      </p>
    );
  const limit = limitBytes(process.env.MONITOR_STORAGE_LIMIT_MB);
  const s = summarize((usage.data ?? []) as UsageRow[]);
  const n = cases.count ?? 0;
  const e = estimate(s, n, limit);
  const projections = [10, 20].map((k) => ({ k, bytes: e.at(k) }));
  return (
    <div className="grid gap-5 px-5 py-4">
      <Meter
        label="Database i Supabase"
        used={s.total}
        limit={limit}
        note={
          process.env.MONITOR_STORAGE_LIMIT_MB
            ? "Grænsen er sat med MONITOR_STORAGE_LIMIT_MB."
            : "Grænsen er Supabases gratisplan (500 MB). Bruger projektet en anden plan, sættes MONITOR_STORAGE_LIMIT_MB."
        }
      />
      {s.checkpointRaw !== null && (
        <Meter
          label="Indsamlingshistorik (nyeste checkpoint)"
          used={s.checkpointRaw}
          limit={CHECKPOINT_LIMIT}
          note={`Indsamleren afviser et checkpoint over 512 MiB. Det gemmes komprimeret (${mb(s.checkpointCompressed)}).`}
        />
      )}
      <table className="w-full text-sm">
        <caption className="mb-1 text-left text-xs subtle">
          Fordeling af databasen
        </caption>
        <tbody>
          {s.areas.map((a) => (
            <tr key={a.key} className="border-t">
              <td className="py-1.5">{a.label}</td>
              <td className="py-1.5 text-right tabular-nums">{mb(a.bytes)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-xs subtle">
        Fra hver offentlig PDF gemmes kun dokumenthovedet: første side, højst
        4.000 tegn. Der er ingen fuldtekstsøgning. De {KEPT_CHECKPOINTS} gemte
        kopier af indsamlingshistorikken udskiftes én ad gangen; kopier fra før
        omlægningen indeholder fuld tekst, indtil de er udskiftet. Kildebelæg og
        kørselsloggen vokser med hver kørsel, også uden nye dokumenter.
      </p>
      {e.perCase !== null && (
        <div className="grid gap-1 text-sm">
          <p>
            {n === 1 ? "1 sag" : n + " sager"} fylder i gennemsnit ca.{" "}
            {mb(e.perCase)} pr. sag.{" "}
            {projections
              .map(
                (x) =>
                  `Med ${x.k} sager: ca. ${mb(x.bytes)} (${Math.round(percent(x.bytes ?? 0, limit))} %)`,
              )
              .join(". ")}
            .
            {e.capacity !== null &&
              ` Der er plads til ca. ${e.capacity} sager i alt.`}
          </p>
          <p className="text-xs subtle">
            Et groft skøn: sager er meget forskellige, og en fulgt sag vokser
            med nye dokumenter. Fælles dele (RSS-arkivet og Supabases egne
            tabeller) er regnet med én gang. Luk sager, der ikke længere skal
            følges, for at frigøre plads.
          </p>
        </div>
      )}
    </div>
  );
}

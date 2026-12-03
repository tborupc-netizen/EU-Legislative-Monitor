import { ExternalLink, Pin } from "lucide-react";
import { caseName, dateTime } from "@/lib/format";
import { setStartCase } from "@/lib/actions";
import type { Phase } from "@/lib/phase";
import { PhaseStepper, StatusPill } from "@/components/marks";

const button =
  "inline-flex items-center gap-1.5 rounded-md border border-input px-3 py-2 text-[13px] whitespace-nowrap hover:bg-surface-hover";

/**
 * The case heading: status, identifiers, title, the derived phase and the tabs (passed as children).
 * The former key-figure tiles live in the tabs, the phase stepper and the documents' right column.
 */
export function CaseHeader({
  id,
  c,
  phase,
  today,
  isStart,
  children,
}: {
  id: string;
  c: {
    title: string | null;
    short_title: string | null;
    details: unknown;
    last_success: string | null;
  };
  phase: Phase | null;
  today: string;
  isStart: boolean;
  children: React.ReactNode;
}) {
  const details = c.details as { commission_reference?: string } | null;
  const ref = id.match(/^(\d+)\/(\d+)\(/);
  const alias = ref ? ref[1] + "_" + Number(ref[2]) : "";
  return (
    <header className="flex flex-col gap-5 border-b px-4 pt-6 md:px-10 md:pt-8">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink-2">
            <StatusPill details={c.details} />
            <span className="font-mono text-xs">{id}</span>
            {details?.commission_reference && (
              <span className="font-mono text-xs">
                {details.commission_reference}
              </span>
            )}
            <span>Opdateret {dateTime(c.last_success)}</span>
          </div>
          <h1
            className="line-clamp-2 text-[clamp(24px,3vw,32px)]"
            title={c.title ?? undefined}
          >
            {caseName(id, c.short_title || c.title)}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            className={button}
            href={
              "https://law-tracker.europa.eu/procedure/" + alias + "?lang=en"
            }
            target="_blank"
            rel="noreferrer"
          >
            EU Law Tracker
            <ExternalLink className="size-3.5" aria-hidden="true" />
          </a>
          <form action={setStartCase}>
            <input type="hidden" name="case_id" value={id} />
            {isStart && <input type="hidden" name="clear" value="1" />}
            <button
              type="submit"
              className={
                button +
                (isStart
                  ? " border-brand bg-brand-tint font-medium hover:bg-brand-tint"
                  : "")
              }
              title={
                isStart
                  ? "Appen åbner på denne sag. Klik for at fjerne."
                  : "Åbn appen direkte på denne sag"
              }
            >
              {isStart && <Pin className="size-3.5" aria-hidden="true" />}
              {isStart ? "Startside" : "Gør til startside"}
            </button>
          </form>
        </div>
      </div>
      {phase && <PhaseStepper phase={phase} today={today} />}
      {children}
    </header>
  );
}

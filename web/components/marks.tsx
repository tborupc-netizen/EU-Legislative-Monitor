/**
 * Small shared marks of redesign 2a: series chip, "Ny"/"Kommende", case status pill, phase bar and
 * phase stepper. Every mark has a text label; colour is never the only signal.
 */
import { cn } from "@/lib/utils";
import { dayMonth, shortDate, status } from "@/lib/format";
import { documentType, seriesChipClass } from "@/lib/present";
import { PHASES, type Phase, type PhaseStep } from "@/lib/phase";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

/**
 * The document series ("ST", "WK", "CM") with its full name in a tooltip. Inside a link the chip is
 * not focusable and the name is read as part of the link instead.
 */
export function SeriesChip({
  series,
  inLink = false,
  className,
}: {
  series: string;
  inLink?: boolean;
  className?: string;
}) {
  const t = documentType(series);
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={inLink ? undefined : 0}
          className={cn(
            "inline-block rounded-sm px-1 py-0.5 text-center font-mono text-[11px] leading-4 font-medium whitespace-nowrap",
            seriesChipClass(series),
            className,
          )}
        >
          {series || "?"}
          {inLink && <span className="sr-only"> ({t.short})</span>}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-72">
        <span className="block font-medium">{t.label}</span>
        {t.description && (
          <span className="block opacity-80">{t.description}</span>
        )}
      </TooltipContent>
    </Tooltip>
  );
}

/** "Ny", "Kommende" and similar short marks. */
export function Mark({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-block rounded-sm bg-fresh px-[7px] py-0.5 text-[11px] leading-4 font-medium whitespace-nowrap text-fresh-ink",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** The case status from CELLAR as a pill: "Under behandling", "Vedtaget" or the raw status. */
export function StatusPill({ details }: { details: unknown }) {
  const label = status(details);
  const tone =
    label === "Vedtaget"
      ? "bg-fresh text-fresh-ink"
      : label === "Under behandling"
        ? "bg-series-st text-series-st-ink"
        : "bg-series-other text-series-other-ink";
  return (
    <span
      className={
        "inline-block rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap " +
        tone
      }
    >
      {label}
    </span>
  );
}

const segment: Record<PhaseStep["state"], string> = {
  done: "bg-brand",
  current: "bg-phase-current",
  upcoming: "bg-idle",
};
const DERIVED =
  "Fasen er udledt af procedurehændelser i EU Law Tracker/CELLAR og afholdte, bekræftede møder.";

/** Five segments and the phase name. Hidden by the caller when the phase is unknown. */
export function PhaseBar({
  phase,
  className,
}: {
  phase: Phase;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-[7px]", className)} title={DERIVED}>
      <div className="flex gap-[3px]" aria-hidden="true">
        {phase.steps.map((s) => (
          <span
            key={s.label}
            className={"h-[5px] flex-1 rounded-[2px] " + segment[s.state]}
          />
        ))}
      </div>
      <span className="text-[13px] text-sidebar-foreground">
        {phase.label}
        <span className="text-faint tab:sr-only">
          {" "}
          · {phase.index + 1} af {PHASES.length}
        </span>
        <span className="sr-only"> (udledt)</span>
      </span>
    </div>
  );
}

function stepNote(step: PhaseStep, index: number, today: string) {
  const sameYear = (iso: string) => iso.slice(0, 4) === today.slice(0, 4);
  if (step.state === "upcoming")
    return step.planned
      ? "Planlagt " + shortDate(step.planned, !sameYear(step.planned))
      : "–";
  if (!step.since) return "–";
  if (step.state === "current" && index > 0)
    return "Siden " + shortDate(step.since, !sameYear(step.since));
  return shortDate(step.since);
}

/** The five phases with their first documented date; on narrow screens only the current phase. */
export function PhaseStepper({ phase, today }: { phase: Phase; today: string }) {
  const current = phase.steps[phase.index];
  return (
    <div title={DERIVED}>
      <div className="tab:hidden">
        <PhaseBar phase={phase} />
        <p className="mt-1 text-xs text-faint">
          {stepNote(current, phase.index, today)}
        </p>
      </div>
      <ol
        className="hidden grid-cols-5 gap-1 tab:grid"
        aria-label={"Fase " + (phase.index + 1) + " af " + PHASES.length + " (udledt af kilderne)"}
      >
        {phase.steps.map((s, i) => (
          <li
            key={s.label}
            className="flex flex-col gap-2"
            aria-current={s.state === "current" ? "step" : undefined}
          >
            <span
              className={"h-1 rounded-[2px] " + segment[s.state]}
              aria-hidden="true"
            />
            <span className="flex flex-col gap-px">
              <span
                className={
                  "text-[13px] " +
                  (s.state === "upcoming"
                    ? "text-faint"
                    : "font-medium text-foreground")
                }
              >
                {s.label}
              </span>
              <span className="text-xs text-faint">
                {stepNote(s, i, today)}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** The date column of the timeline: day large, month and year below. Upcoming days in brand. */
export function SpineDate({
  date,
  end,
  today,
  upcoming = false,
  muted = false,
  empty = "–",
}: {
  date: string | null;
  end?: string | null;
  /** Today's ISO date: the year is shown only for other years. */
  today: string;
  upcoming?: boolean;
  /** A document date rather than a meeting date: shown in grey. */
  muted?: boolean;
  empty?: string;
}) {
  if (!date)
    return (
      <span className="block text-right text-[22px] leading-none font-semibold text-faint">
        {empty}
      </span>
    );
  const d = dayMonth(date);
  const last = end && end > date ? dayMonth(end) : null;
  return (
    <time dateTime={date} className="flex flex-col items-end pt-0.5">
      <span
        className={cn(
          "text-[22px] leading-none font-semibold",
          upcoming && "text-brand",
          muted && "text-faint",
        )}
      >
        {d.day}
        {last && <span className="text-sm">–{last.day}</span>}
      </span>
      <span className="mt-[3px] text-xs text-faint">{d.month}</span>
      {String(d.year) !== today.slice(0, 4) && (
        <span className="text-[11px] text-faint">{d.year}</span>
      )}
    </time>
  );
}

/** The dot and line of the timeline: held (filled), upcoming (open) or no meeting (grey ring). */
export function SpineDot({
  kind,
}: {
  kind: "held" | "upcoming" | "none";
}) {
  return (
    <div className="flex flex-col items-center" aria-hidden="true">
      <span
        className={cn(
          "mt-1.5 size-[11px] shrink-0 rounded-full border-2",
          kind === "none"
            ? "border-unpublished-line bg-card"
            : kind === "upcoming"
              ? "border-brand bg-card"
              : "border-brand bg-brand",
        )}
      />
      <span className="mt-1 w-px flex-1 bg-spine" />
    </div>
  );
}

/** Grid of one timeline entry: date, spine, content. */
export const spineRow =
  "grid grid-cols-[44px_20px_minmax(0,1fr)] gap-3 tab:grid-cols-[56px_20px_minmax(0,1fr)]";

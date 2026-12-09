import { ExternalLink, Info, Pin } from "lucide-react";
import { caseTitle, status } from "@/lib/format";
import { euDkStatusLink } from "@/lib/document-labels";
import { setStartCase } from "@/lib/actions";
import { isAdopted, type Phase } from "@/lib/phase";
import { PhaseStepper, StatusPill } from "@/components/marks";
import { CloseCase } from "@/components/close-case";

const closeErrors: Record<string, string> = {
  bekraeft:
    "Sagen blev ikke lukket. Skriv sagsnummeret præcist for at bekræfte.",
  "foelger-ikke": "Sagen blev ikke lukket, fordi du ikke følger den.",
};

const button =
  "inline-flex items-center gap-1.5 rounded-md border border-input px-3 py-2 text-[13px] whitespace-nowrap hover:bg-surface-hover";

/**
 * The case heading: status, title, identifiers, the derived phase and the tabs (passed as children).
 * The former key-figure tiles live in the tabs, the phase stepper and the documents' right column.
 */
export function CaseHeader({
  id,
  c,
  phase,
  today,
  isStart,
  follows = false,
  shared = null,
  closing = false,
  closeError,
  children,
}: {
  id: string;
  c: {
    title: string | null;
    short_title: string | null;
    details: unknown;
  };
  phase: Phase | null;
  today: string;
  isStart: boolean;
  /** The user follows the case and can close it. */
  follows?: boolean;
  /** Others follow the case too, so closing only removes it from the user's overview (null: unknown). */
  shared?: boolean | null;
  /** The case is closed and waits for deletion in the next daily run. */
  closing?: boolean;
  closeError?: string;
  children: React.ReactNode;
}) {
  const details = c.details as {
    commission_reference?: string;
    eu_dk_status_url?: string;
  } | null;
  // The status sheet on eu.dk; the session in its address comes from Folketingets åbne data.
  const statusSheet = euDkStatusLink(details?.eu_dk_status_url);
  const heading = caseTitle(id, c);
  // An adopted case needs no more following: remind the user to close it.
  const adopted = isAdopted(status(c.details), phase);
  const ref = id.match(/^(\d+)\/(\d+)\(/);
  const alias = ref ? ref[1] + "_" + Number(ref[2]) : "";
  return (
    <header className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div>
            <StatusPill details={c.details} />
          </div>
          <h1
            className="line-clamp-2 text-[clamp(24px,3vw,32px)] leading-[1.2]"
            title={c.title ?? undefined}
          >
            {heading}
          </h1>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs text-ink-2">
            <span>{id}</span>
            {details?.commission_reference &&
              (statusSheet ? (
                <a
                  href={statusSheet}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 hover:underline"
                  title="Åbn statusbladet på eu.dk (Folketingets EU-Oplysning)"
                  aria-label={
                    "Statusblad for " +
                    details.commission_reference +
                    " på eu.dk"
                  }
                >
                  {details.commission_reference}
                  <ExternalLink className="size-3" aria-hidden="true" />
                </a>
              ) : (
                <span>{details.commission_reference}</span>
              ))}
          </div>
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
          {follows && <CloseCase id={id} name={heading} shared={shared} />}
          <form action={setStartCase}>
            <input type="hidden" name="case_id" value={id} />
            {isStart && <input type="hidden" name="clear" value="1" />}
            <button
              type="submit"
              className={
                "inline-grid size-[38px] place-items-center rounded-md border border-input hover:bg-surface-hover " +
                (isStart
                  ? "border-brand bg-brand-tint text-brand hover:bg-brand-tint"
                  : "text-ink-2")
              }
              aria-pressed={isStart}
              aria-label={isStart ? "Fjern som startside" : "Gør til startside"}
              title={
                isStart
                  ? "Appen åbner på denne sag. Klik for at fjerne."
                  : "Gør til startside: åbn appen direkte på denne sag"
              }
            >
              <Pin
                className="size-4"
                fill={isStart ? "currentColor" : "none"}
                aria-hidden="true"
              />
            </button>
          </form>
        </div>
      </div>
      {closing && (
        <p
          role="status"
          className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-warning-ink dark:border-amber-900 dark:bg-amber-950"
        >
          Sagen er lukket. Indsamlingen er stoppet, og sagens data slettes ved
          næste daglige kørsel, medmindre nogen følger den igen inden da.
        </p>
      )}
      {follows && adopted && !closing && (
        <div
          className="flex items-start gap-2.5 rounded-lg border border-brand/25 bg-brand-tint px-4 py-2.5 text-sm"
          data-testid="adopted-reminder"
        >
          <Info
            className="mt-0.5 size-4 shrink-0 text-brand"
            aria-hidden="true"
          />
          <p>
            Sagen er vedtaget. Du kan med fordel lukke den, så den ikke fylder i
            dit overblik.{" "}
            {shared
              ? "Andre følger den også, så den fjernes kun fra dit eget overblik. "
              : ""}
            <CloseCase id={id} name={heading} shared={shared} trigger="link" />
          </p>
        </div>
      )}
      {closeError && closeErrors[closeError] && (
        <p role="alert" className="text-sm text-destructive">
          {closeErrors[closeError]}
        </p>
      )}
      {phase && <PhaseStepper phase={phase} today={today} />}
      {children}
    </header>
  );
}

import type { AppKey } from "@/lib/apps";
import { cn } from "@/lib/utils";

/*
 * Logomærkerne for TrackEU og søsterapplikationerne.
 *
 * Fælles formsprog: få, kraftige geometriske former i to toner på et 24x24-net.
 * Alt tegnes i currentColor, og den svage tone er samme farve med TONE som
 * opacitet, så mærkerne kan lægges på en hvilken som helst flade.
 */
const TONE = 0.5;

type MarkProps = { className?: string };

/** HvemSigerEU: to talebobler i dialog, Folketinget og EU-Parlamentet. */
export function HvemSigerEuMark({ className }: MarkProps) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={cn("h-4 w-4", className)} aria-hidden="true" focusable="false">
      <path
        d="M16.2 8.53A6.5 6.5 0 0 1 22 15v5.5a1.5 1.5 0 0 1-1.5 1.5H15a6.5 6.5 0 0 1-6.47-5.8A7.7 7.7 0 0 0 16.2 8.53z"
        opacity={TONE}
      />
      <path d="M8.5 2a6.5 6.5 0 0 1 0 13h-5A1.5 1.5 0 0 1 2 13.5v-5A6.5 6.5 0 0 1 8.5 2z" />
    </svg>
  );
}

/** NextEU: dobbelt pil frem mod den kommende lovgivning. */
export function NextEuMark({ className }: MarkProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="4"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cn("h-4 w-4", className)}
      aria-hidden="true"
      focusable="false"
    >
      <path d="m5 5.5 6.5 6.5L5 18.5" opacity={TONE} />
      <path d="m12.8 5.5 6.5 6.5-6.5 6.5" />
    </svg>
  );
}

/** TrackEU: en ring, der viser, hvor langt sagen er nået. */
export function TrackEuMark({ className }: MarkProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="4"
      strokeLinecap="round"
      className={cn("h-4 w-4", className)}
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 3.8A8.2 8.2 0 0 0 3.8 12" opacity={TONE} />
      <path d="M12 3.8A8.2 8.2 0 1 1 3.8 12" />
      <circle cx="12" cy="12" r="3.1" fill="currentColor" stroke="none" />
    </svg>
  );
}

/** EUtemplate: en dagsordensskabelon med overskrift, punkter og felter, der skal udfyldes. */
export function EuTemplateMark({ className }: MarkProps) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={cn("h-4 w-4", className)} aria-hidden="true" focusable="false">
      <rect x="2" y="2" width="20" height="5.6" rx="2" />
      <rect x="2" y="9.2" width="5.6" height="5.6" rx="2" />
      <rect x="9.2" y="9.2" width="12.8" height="5.6" rx="2" opacity={TONE} />
      <rect x="2" y="16.4" width="5.6" height="5.6" rx="2" />
      <rect x="9.2" y="16.4" width="12.8" height="5.6" rx="2" opacity={TONE} />
    </svg>
  );
}

/**
 * Logomærket i sin egen flade (sidebjælke, applikationsskifter). Hver
 * applikation har sin egen farve.
 */
export function BrandTile({ className, app = "trackeu" }: { className?: string; app?: AppKey | "eutemplate" }) {
  const { Mark, color } = {
    hvemsigereu: { Mark: HvemSigerEuMark, color: "bg-[#A6192E]" },
    nexteu: { Mark: NextEuMark, color: "bg-[#2563EB]" },
    trackeu: { Mark: TrackEuMark, color: "bg-[#15803D]" },
    eutemplate: { Mark: EuTemplateMark, color: "bg-[#C2700A]" }
  }[app];

  return (
    <span
      className={cn(
        "flex aspect-square size-8 shrink-0 items-center justify-center rounded-lg text-[#fafafa]",
        color,
        className
      )}
    >
      <Mark className="size-5" />
    </span>
  );
}

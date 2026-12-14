import { Landmark } from "lucide-react";

import type { AppKey } from "@/lib/apps";
import { cn } from "@/lib/utils";

/** Otte prikker i en krans (EU-stjernekransen) omkring (cx, cy). */
function starRing(cx: number, cy: number, radius: number): Array<[number, number]> {
  return Array.from({ length: 8 }, (_, index) => {
    const angle = (index * Math.PI) / 4 - Math.PI / 2;
    return [Math.round((cx + radius * Math.cos(angle)) * 100) / 100, Math.round((cy + radius * Math.sin(angle)) * 100) / 100];
  });
}

const NEXTEU_STARS = starRing(12, 14.6, 3);
const HVEMSIGEREU_STARS = starRing(12, 10.4, 4);

/**
 * NextEU's logomærke: et kalenderblad (planlægning) med EU-stjernekransen –
 * i samme streg og opbygning som HvemSigerEU's taleboble. Tegnes i
 * currentColor.
 */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={cn("h-4 w-4", className)} aria-hidden="true" focusable="false">
      <rect x="3.75" y="5" width="16.5" height="15.5" rx="3.25" stroke="currentColor" strokeWidth="1.6" />
      <path d="M3.75 9.4h16.5M8.25 3v3.6M15.75 3v3.6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      {NEXTEU_STARS.map(([cx, cy]) => (
        <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="0.8" fill="currentColor" />
      ))}
    </svg>
  );
}

/** HvemSigerEU's mærke (taleboble med stjernekrans) – bruges i applikationsskifteren. */
export function HvemSigerEuMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={cn("h-4 w-4", className)} aria-hidden="true" focusable="false">
      <path
        d="M20.5 8.75A4.75 4.75 0 0 0 15.75 4h-7.5A4.75 4.75 0 0 0 3.5 8.75v3.5A4.75 4.75 0 0 0 8.25 17h.35v3.05a.7.7 0 0 0 1.12.56L13.6 17h2.15a4.75 4.75 0 0 0 4.75-4.75z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      {HVEMSIGEREU_STARS.map(([cx, cy]) => (
        <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="0.85" fill="currentColor" />
      ))}
    </svg>
  );
}

/** Logomærket i sin egen flade (sidebjælke, applikationsskifter). */
export function BrandTile({ className, app = "trackeu" }: { className?: string; app?: AppKey }) {
  const { Mark, color } = {
    hvemsigereu: { Mark: HvemSigerEuMark, color: "bg-[#A6192E]" },
    nexteu: { Mark: BrandMark, color: "bg-[#2563EB]" },
    trackeu: { Mark: Landmark, color: "bg-[#15803D]" }
  }[app];

  return (
    <span
      className={cn(
        "flex aspect-square size-8 shrink-0 items-center justify-center rounded-lg text-white",
        color,
        className
      )}
    >
      <Mark className="size-5" aria-hidden="true" />
    </span>
  );
}

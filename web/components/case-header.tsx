import {
  CalendarDays,
  ExternalLink,
  FileText,
  Pin,
  PinOff,
  Sparkles,
} from "lucide-react";
import { caseName, date } from "@/lib/format";
import { setStartCase } from "@/lib/actions";
import { bodyKind } from "@/components/meetings";
import { StatusBadge } from "@/components/overview";

export function CaseHeader({
  id,
  c,
  meeting,
  documentCount,
  newCount,
  isStart,
}: {
  id: string;
  c: {
    title: string | null;
    short_title: string | null;
    details: unknown;
    last_success: string | null;
  };
  meeting?: {
    meeting_date: string | null;
    body: string | null;
    title: string | null;
    event_id: string | null;
  } | null;
  documentCount: number;
  newCount: number;
  isStart: boolean;
}) {
  const details = c.details as { commission_reference?: string } | null;
  const ref = id.match(/^(\d+)\/(\d+)\(/);
  const alias = ref ? ref[1] + "_" + Number(ref[2]) : "";
  const tiles = [
    {
      icon: CalendarDays,
      tone: "text-teal-700 bg-teal-50",
      label: "Næste møde",
      value: meeting ? date(meeting.meeting_date) : "Intet planlagt",
      note: meeting
        ? bodyKind(
            meeting.body ?? meeting.title ?? "",
            Boolean(meeting.event_id),
          ).label +
          " · " +
          (meeting.body ?? meeting.title ?? "")
        : "Ingen bekræftede kommende møder",
    },
    {
      icon: FileText,
      tone: "text-sky-700 bg-sky-50",
      label: "Dokumenter",
      value: String(documentCount),
      note: "Grunddokumenter i sagen",
    },
    {
      icon: Sparkles,
      tone: "text-emerald-700 bg-emerald-50",
      label: "Nyt de seneste 14 dage",
      value: String(newCount),
      note: "Nye dokumenter og versioner",
    },
  ];
  return (
    <header className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <StatusBadge details={c.details} />
            <span className="font-mono">{id}</span>
            {details?.commission_reference && (
              <span className="font-mono">{details.commission_reference}</span>
            )}
            <span>Opdateret {date(c.last_success, true)}</span>
          </div>
          <h1 className="line-clamp-2" title={c.title ?? undefined}>
            {caseName(id, c.short_title || c.title)}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <a
            className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 hover:bg-muted"
            href={
              "https://law-tracker.europa.eu/procedure/" + alias + "?lang=en"
            }
            target="_blank"
            rel="noreferrer"
          >
            EU Law Tracker
            <ExternalLink className="size-3.5" />
          </a>
          <form action={setStartCase}>
            <input type="hidden" name="case_id" value={id} />
            {isStart && <input type="hidden" name="clear" value="1" />}
            <button
              type="submit"
              className={
                "inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 " +
                (isStart
                  ? "border-primary bg-accent text-primary"
                  : "hover:bg-muted")
              }
              title="Åbn appen direkte på denne sag"
            >
              {isStart ? (
                <PinOff className="size-3.5" />
              ) : (
                <Pin className="size-3.5" />
              )}
              {isStart ? "Startside" : "Gør til startside"}
            </button>
          </form>
        </div>
      </div>
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        {tiles.map((t) => (
          <div
            key={t.label}
            className="flex items-start gap-3 rounded-lg border bg-white px-3 py-2 sm:px-4 sm:py-3"
          >
            <t.icon
              className={
                "hidden size-9 shrink-0 rounded-md p-2 sm:block " + t.tone
              }
              aria-hidden="true"
            />
            <div className="min-w-0">
              <p className="text-xs font-medium text-muted-foreground">
                {t.label}
              </p>
              <p className="text-sm font-semibold leading-6 sm:text-lg">
                {t.value}
              </p>
              <p
                className="hidden truncate text-xs text-muted-foreground sm:block"
                title={t.note}
              >
                {t.note}
              </p>
            </div>
          </div>
        ))}
      </div>
    </header>
  );
}

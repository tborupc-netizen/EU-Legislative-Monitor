import type { documentGroups } from "@/lib/documents";
import { DocumentTable, type NextMeetingSummary } from "./document-table";

export function Documents({
  caseId,
  data,
  initialDocument,
  next,
  today,
}: {
  caseId: string;
  data: Awaited<ReturnType<typeof documentGroups>>;
  initialDocument?: string;
  next: NextMeetingSummary;
  today: string;
}) {
  const { groups, blocks } = data;
  return (
    <DocumentTable
      key={caseId}
      groups={groups}
      blocks={blocks}
      initialDocument={initialDocument}
      next={next}
      today={today}
    />
  );
}

import { documentGroups } from "@/lib/documents";
import { DocumentTable, type NextMeetingSummary } from "./document-table";

export async function Documents({
  caseId,
  initialDocument,
  next,
  today,
}: {
  caseId: string;
  initialDocument?: string;
  next: NextMeetingSummary;
  today: string;
}) {
  const { groups, blocks } = await documentGroups(caseId);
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

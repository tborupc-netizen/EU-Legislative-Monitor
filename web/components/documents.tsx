import { documentGroups } from "@/lib/documents";
import { DocumentTable, type NextMeetingSummary } from "./document-table";

export async function Documents({
  caseId,
  unlinked = false,
  initialDocument,
  next,
  today,
}: {
  caseId: string;
  unlinked?: boolean;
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
      unlinked={unlinked}
      initialDocument={initialDocument}
      next={next}
      today={today}
    />
  );
}

import { documentGroups } from "@/lib/documents";
import { DocumentTable } from "./document-table";

export async function Documents({
  caseId,
  unlinked = false,
  initialDocument,
}: {
  caseId: string;
  unlinked?: boolean;
  initialDocument?: string;
}) {
  const groups = await documentGroups(caseId);
  return (
    <DocumentTable
      key={caseId}
      groups={groups}
      unlinked={unlinked}
      initialDocument={initialDocument}
    />
  );
}

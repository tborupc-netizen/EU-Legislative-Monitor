"use server";
import { revalidatePath, updateTag } from "next/cache";
import { CORPUS_TAG } from "@/lib/corpus";
import { getClient } from "@/lib/server";
import { readDocument } from "@/lib/documents";

export async function documentDetails(baseId: string) {
  if (typeof baseId !== "string" || baseId.length > 128)
    throw new Error("Ugyldigt dokumentnummer.");
  return readDocument(baseId);
}

export async function reviewDocument(
  relationId: string,
  decision: "approved" | "rejected",
  reason: string,
) {
  const db = await getClient();
  if (
    !["approved", "rejected"].includes(decision) ||
    typeof relationId !== "string" ||
    relationId.length > 2500 ||
    typeof reason !== "string" ||
    !reason.trim() ||
    reason.length > 500
  )
    return false;
  const { error } = await db.rpc("monitor_review_relation", {
    p_relation_id: relationId,
    p_decision: decision,
    p_reason: reason.trim(),
  });
  if (error) return false;
  // The decision changes the collected data shown to every user.
  updateTag(CORPUS_TAG);
  revalidatePath("/", "layout");
  return true;
}

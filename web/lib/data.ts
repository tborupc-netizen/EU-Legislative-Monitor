import "server-only";
import { cache } from "react";
import { getClient } from "./server";
import { rows } from "./format";

/**
 * The signed-in user's followed cases. React's cache() deduplicates the query between the layout
 * and the page of a single request. Nothing is shared between requests or users, and RLS on
 * monitor_watches still decides which rows the user's own session can read.
 */
export const myCases = cache(async () => {
  const db = await getClient();
  return rows(await db.from("monitor_my_cases").select("*").order("case_id"));
});

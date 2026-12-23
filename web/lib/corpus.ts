import "server-only";
import { unstable_cache } from "next/cache";
import { cache } from "react";
import { getClient } from "./server";
import { todayIso } from "./format";

/** Expired by updateTag() when an operator reviews a relation (lib/document-actions.ts). */
export const CORPUS_TAG = "corpus";
/** No entry is used longer than this, also when the database is changed without a new run. */
const MAX_AGE_S = 6 * 60 * 60;

export type Db = Awaited<ReturnType<typeof getClient>>;

/** Carries a usable but incomplete result out of unstable_cache, which never stores a throw. */
class Uncached extends Error {
  constructor(readonly value: unknown) {
    super("Resultatet gemmes ikke");
  }
}

/**
 * What the collected data depends on: the latest published run, the Danish date (a meeting is
 * upcoming or past), a six-hour period and the build, because a hosted cache outlives a deployment
 * and the stored values are derived by this code. A changed part gives new keys, so an outdated
 * entry is never served while it is being refreshed.
 */
const corpusVersion = cache(async () => {
  const db = await getClient();
  const { data, error } = await db
    .from("monitor_run_quality")
    .select("run_id,observed")
    .order("observed", { ascending: false })
    .limit(1)
    .maybeSingle();
  if (error) throw Error("Data kunne ikke hentes.");
  return [
    process.env.CORPUS_BUILD,
    data?.run_id,
    data?.observed,
    todayIso(),
    Math.floor(Date.now() / 1000 / MAX_AGE_S),
  ].join("|");
});

/**
 * Reads collected data through a server cache shared by all signed-in users.
 *
 * Use it ONLY for data that RLS shows identically to every signed-in user (cases, documents,
 * meetings, events). Never for monitor_watches, monitor_my_*, notifications or requests: the
 * user's own rows are read directly on every request. The session is verified before every lookup.
 *
 * `key` must contain everything `read` depends on. `read` calls `skip()` when its result must not
 * be stored, e.g. because an optional part could not be read.
 */
export async function shared<T>(
  name: string,
  key: string,
  read: (db: Db, skip: () => void) => Promise<T>,
): Promise<T> {
  const [db, version] = await Promise.all([getClient(), corpusVersion()]);
  const stored = unstable_cache(
    async () => {
      let keep = true;
      const value = await read(db, () => {
        keep = false;
      });
      if (!keep) throw new Uncached(value);
      return value;
    },
    [name, key, version],
    { tags: [CORPUS_TAG], revalidate: MAX_AGE_S },
  );
  try {
    return await stored();
  } catch (error) {
    if (error instanceof Uncached) return error.value as T;
    throw error;
  }
}

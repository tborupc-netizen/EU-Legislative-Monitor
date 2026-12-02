import "server-only";

/**
 * Reads every row in pages of 400 with a deterministic order. PostgREST caps one response at the
 * project's max_rows (1000 by default), so a single unbounded or fixed-limit request can silently
 * drop rows; the ranges here never exceed the cap and continue until a short page.
 */
export async function pages<T>(
  query: (
    start: number,
    end: number,
  ) => PromiseLike<{ data: T[] | null; error: unknown }>,
) {
  const rows: T[] = [];
  for (let from = 0; ; from += 400) {
    const { data, error } = await query(from, from + 399);
    if (error || !data) throw new Error("Data kunne ikke hentes.");
    rows.push(...data);
    if (data.length < 400) return rows;
  }
}

/** Reads keys in chunks of 30, at most six chunks at a time, and keeps the original order. */
export async function byIds<T>(
  ids: string[],
  read: (keys: string[]) => Promise<T[]>,
) {
  const chunks: string[][] = [];
  for (let i = 0; i < ids.length; i += 30) chunks.push(ids.slice(i, i + 30));
  const results: T[][] = new Array(chunks.length);
  let next = 0;
  async function worker() {
    while (next < chunks.length) {
      const index = next++;
      results[index] = await read(chunks[index]);
    }
  }
  await Promise.all(Array.from({ length: Math.min(6, chunks.length) }, worker));
  return results.flat();
}

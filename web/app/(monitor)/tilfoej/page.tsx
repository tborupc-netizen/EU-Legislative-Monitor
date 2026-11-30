import { getClient } from "@/lib/server";
import { follow } from "@/lib/actions";
import { Button } from "@/components/ui/button";
import { rows, date, caseName } from "@/lib/format";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ status?: string }>;
}) {
  const db = await getClient();
  const [pending, known] = await Promise.all([
    db
      .from("monitor_case_requests")
      .select("identifier,status,created_at")
      .order("created_at", { ascending: false }),
    db.from("monitor_cases").select("case_id,short_title").order("case_id"),
  ]);
  const status = (await searchParams).status;
  return (
    <>
      <h1>Tilføj lovgivningssag</h1>
      <section className="panel max-w-3xl space-y-4 p-5">
        <h2>Følg en sag</h2>
        <form action={follow} className="grid gap-4">
          <label className="field">
            Identifikator
            <input
              name="identifier"
              required
              maxLength={400}
              placeholder="Sagsnummer, COM, CELEX eller EUR-Lex-link"
              list="known"
            />
          </label>
          <datalist id="known">
            {rows(known).map((c) => (
              <option key={c.case_id} value={c.case_id ?? ""}>
                {caseName(c.case_id, c.short_title)}
              </option>
            ))}
          </datalist>
          <p className="subtle">
            Kendte sager føjes til dit overblik. Nye sager afventer
            identitetskontrol og indsamling.
          </p>
          <Button className="justify-self-start">Tilføj</Button>
        </form>
        {status && (
          <p role="status">
            {status === "pending"
              ? "Anmodningen afventer behandling."
              : status === "followed"
                ? "Du følger nu sagen."
                : "Kontrollér identifikatoren, og prøv igen."}
          </p>
        )}
      </section>
      <section className="panel">
        <h2 className="panel-head">Mine anmodninger</h2>
        {rows(pending).map((r) => (
          <div className="lineitem" key={r.identifier}>
            <strong>{r.identifier}</strong>
            <span>{r.status === "pending" ? "Afventer" : "Tilføjet"}</span>
            <span>{date(r.created_at)}</span>
          </div>
        ))}
        {!pending.data?.length && (
          <p className="empty">Ingen afventende anmodninger.</p>
        )}
      </section>
    </>
  );
}

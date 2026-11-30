import { getClient } from "@/lib/server";
import { settings, logout } from "@/lib/actions";
import { rows, caseName } from "@/lib/format";
import { Button } from "@/components/ui/button";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ status?: string }>;
}) {
  const db = await getClient();
  const watches = rows(
    await db.from("monitor_my_cases").select("*").order("case_id"),
  );
  const status = (await searchParams).status;
  return (
    <>
      <h1>Indstillinger</h1>
      {status && (
        <p role="status">
          {status === "gemt"
            ? "Indstillingerne er gemt."
            : "Vælg mindst ét sprog."}
        </p>
      )}
      <section className="panel">
        <h2 className="panel-head">Personlig overvågning</h2>
        {watches.map((w) => (
          <form action={settings} key={w.case_id} className="lineitem">
            <input type="hidden" name="case_id" value={w.case_id ?? ""} />
            <strong>{caseName(w.case_id, w.short_title)}</strong>
            <label>
              <input
                type="checkbox"
                name="active"
                defaultChecked={!!w.active}
              />{" "}
              Aktiv
            </label>
            {["da", "en"].map((l) => (
              <label key={l}>
                <input
                  type="checkbox"
                  name="language"
                  value={l}
                  defaultChecked={w.languages?.includes(l)}
                />{" "}
                {l === "da" ? "Dansk" : "Engelsk"}
              </label>
            ))}
            <Button variant="outline">Gem</Button>
          </form>
        ))}
        {!watches.length && (
          <p className="empty">Du følger endnu ingen sager.</p>
        )}
      </section>
      <form action={logout}>
        <Button variant="outline">Log ud</Button>
      </form>
    </>
  );
}

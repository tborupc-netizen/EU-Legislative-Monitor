import { getClient } from "@/lib/server";
import { caseNames } from "@/lib/data";
import { settings, logout, mailSettings } from "@/lib/actions";
import { rows, caseLabel, date, LABEL_MAX } from "@/lib/format";
import { eventCategories, notificationStatus } from "@/lib/requests";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Storage } from "@/components/storage";

const statusMessages: Record<string, string> = {
  gemt: "Indstillingerne er gemt.",
  sprog: "Vælg mindst ét sprog.",
  haendelser: "Vælg mindst én hændelsestype.",
  titel: "Populærtitlen må højst være " + LABEL_MAX + " tegn.",
};

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ status?: string }>;
}) {
  const db = await getClient();
  const [cases, watches, global, history] = await Promise.all([
    caseNames(),
    db.from("monitor_watches").select("*").order("case_id"),
    db
      .from("monitor_notification_settings")
      .select("email_enabled")
      .maybeSingle(),
    db
      .from("monitor_my_notifications")
      .select("*")
      .order("created_at", { ascending: false })
      .limit(10),
  ]);
  if (global.error) throw Error("Databaseopslag mislykkedes");
  const names = new Map(cases.map((c) => [c.case_id, caseLabel(c.case_id, c)]));
  const emailEnabled = global.data?.email_enabled ?? true;
  const status = (await searchParams).status;
  return (
    <>
      <h1>Indstillinger</h1>
      {status && (
        <p role="status">{statusMessages[status] ?? statusMessages.gemt}</p>
      )}
      <section className="panel" aria-labelledby="mail-title">
        <h2 id="mail-title" className="panel-head">
          Daglig mail
        </h2>
        <form action={mailSettings} className="space-y-3 px-5 py-4">
          <div className="flex items-center gap-3">
            <Switch
              id="email_enabled"
              name="email_enabled"
              defaultChecked={emailEnabled}
            />
            <Label htmlFor="email_enabled">
              Modtag én samlet mail pr. dag med ændringer i mine aktive sager
            </Label>
          </div>
          <p className="text-sm subtle">
            Der sendes ingen mail på dage uden relevante ændringer. Første
            import af en sag sender ikke historiske dokumenter. Mails sendes
            først, når driftsansvarlig har aktiveret produktionsudsendelse.
          </p>
          <Button variant="outline" size="sm">
            Gem mailindstilling
          </Button>
        </form>
      </section>
      <section className="panel" aria-labelledby="watch-title">
        <h2 id="watch-title" className="panel-head">
          Overvågning pr. sag
        </h2>
        {rows(watches).map((w) => {
          const all = !w.event_types?.length;
          const id = w.case_id.replace(/[^0-9A-Za-z]/g, "");
          return (
            <form
              action={settings}
              key={w.case_id}
              className="space-y-4 border-b px-5 py-4 last:border-0"
              aria-label={
                "Indstillinger for " + (names.get(w.case_id) ?? w.case_id)
              }
            >
              <input type="hidden" name="case_id" value={w.case_id} />
              <div className="flex flex-wrap items-baseline gap-2">
                <strong>{names.get(w.case_id) ?? w.case_id}</strong>
                <span className="text-xs subtle">{w.case_id}</span>
              </div>
              <div className="grid max-w-xs gap-1.5">
                <Label htmlFor={id + "-label"}>Populærtitel</Label>
                <Input
                  id={id + "-label"}
                  name="label"
                  maxLength={LABEL_MAX}
                  defaultValue={w.label ?? ""}
                  autoComplete="off"
                  aria-describedby={id + "-label-help"}
                />
                <p id={id + "-label-help"} className="text-xs subtle">
                  Vises i menuen. Højst {LABEL_MAX} tegn.
                </p>
              </div>
              <div className="flex flex-wrap gap-x-8 gap-y-3">
                <div className="flex items-center gap-2">
                  <Switch
                    id={id + "-active"}
                    name="active"
                    defaultChecked={w.active}
                  />
                  <Label htmlFor={id + "-active"}>Aktiv overvågning</Label>
                </div>
                <div className="flex items-center gap-2">
                  <Switch
                    id={id + "-email"}
                    name="email"
                    defaultChecked={w.email}
                  />
                  <Label htmlFor={id + "-email"}>Mailnotifikationer</Label>
                </div>
              </div>
              <fieldset className="space-y-2">
                <legend className="text-sm font-medium">Sprog</legend>
                <div className="flex flex-wrap gap-x-6 gap-y-2">
                  {[
                    ["da", "Dansk"],
                    ["en", "Engelsk"],
                  ].map(([code, label]) => (
                    <div key={code} className="flex items-center gap-2">
                      <Checkbox
                        id={id + "-lang-" + code}
                        name="language"
                        value={code}
                        defaultChecked={w.languages?.includes(code)}
                      />
                      <Label
                        htmlFor={id + "-lang-" + code}
                        className="font-normal"
                      >
                        {label}
                      </Label>
                    </div>
                  ))}
                </div>
              </fieldset>
              <fieldset className="space-y-2">
                <legend className="text-sm font-medium">
                  Hændelsestyper i mailen
                </legend>
                <div className="grid gap-2 sm:grid-cols-2">
                  {Object.entries(eventCategories).map(([code, label]) => (
                    <div key={code} className="flex items-center gap-2">
                      <Checkbox
                        id={id + "-event-" + code}
                        name="event"
                        value={code}
                        defaultChecked={all || w.event_types.includes(code)}
                      />
                      <Label
                        htmlFor={id + "-event-" + code}
                        className="font-normal"
                      >
                        {label}
                      </Label>
                    </div>
                  ))}
                </div>
              </fieldset>
              <Button variant="outline" size="sm">
                Gem
              </Button>
            </form>
          );
        })}
        {!watches.data?.length && (
          <p className="empty">Du følger endnu ingen sager.</p>
        )}
      </section>
      <section className="panel" aria-labelledby="history-title">
        <h2 id="history-title" className="panel-head">
          Seneste daglige mails
        </h2>
        {rows(history).map((n) => (
          <div className="lineitem" key={n.notification_id}>
            <span className="min-w-0">
              <strong className="block truncate text-sm">{n.subject}</strong>
              <span className="text-xs subtle">{date(n.digest_day)}</span>
            </span>
            <span className="tag">
              {notificationStatus[n.status ?? ""] ?? n.status}
            </span>
          </div>
        ))}
        {!history.data?.length && (
          <p className="empty">Ingen mails er dannet endnu.</p>
        )}
      </section>
      <section className="panel" aria-labelledby="storage-title">
        <h2 id="storage-title" className="panel-head">
          Lagerplads
        </h2>
        <Storage />
      </section>
      <form action={logout}>
        <Button variant="outline">Log ud</Button>
      </form>
    </>
  );
}

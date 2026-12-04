import Link from "next/link";
import { Check, CircleAlert, RotateCcw, X } from "lucide-react";
import { getClient } from "@/lib/server";
import { cancelRequest, follow, retryRequest } from "@/lib/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { rows, date, caseName, caseUrl, LABEL_MAX } from "@/lib/format";
import {
  canCancel,
  canRetry,
  requestStatus,
  requestStep,
  requestSteps,
} from "@/lib/requests";

const messages: Record<string, string> = {
  pending: "Anmodningen afventer behandling ved næste indsamling.",
  followed: "Du følger nu sagen.",
  annulleret: "Anmodningen er annulleret.",
  "kan-ikke-annulleres":
    "Anmodningen kan ikke annulleres, fordi behandlingen er i gang eller afsluttet.",
  genforsoeg: "Anmodningen behandles igen ved næste indsamling.",
  vent: "Genforsøg er muligt én gang i timen og højst ti gange.",
  graense: "Du har allerede 20 åbne anmodninger.",
  ugyldig: "Kontrollér identifikatoren, og prøv igen.",
  titel: "Skriv en populærtitel på højst " + LABEL_MAX + " tegn.",
};

function Progress({ status }: { status: string | null }) {
  const step = requestStep(status);
  const problem = ["failed", "unidentified"].includes(status ?? "");
  return (
    <ol
      className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs"
      aria-label="Fremdrift"
    >
      {requestSteps.map((label, i) => {
        const done = i < step || (i === step && step === 3);
        const current = i === step && step < 3;
        return (
          <li key={label} className="flex items-center gap-1">
            <span
              className={
                "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 " +
                (done
                  ? "border-primary/40 bg-primary/5"
                  : current
                    ? problem
                      ? "border-amber-600 font-semibold"
                      : "border-foreground/40 font-semibold"
                    : "text-muted-foreground")
              }
              aria-current={current ? "step" : undefined}
            >
              {done && <Check className="size-3" aria-hidden />}
              {current && problem && (
                <CircleAlert className="size-3" aria-hidden />
              )}
              {label}
            </span>
            {i < requestSteps.length - 1 && (
              <span aria-hidden className="text-muted-foreground">
                ›
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ status?: string }>;
}) {
  const db = await getClient();
  const [requests, known] = await Promise.all([
    db
      .from("monitor_my_requests")
      .select("*")
      .order("created_at", { ascending: false }),
    db.from("monitor_cases").select("case_id,short_title").order("case_id"),
  ]);
  const status = (await searchParams).status;
  const list = rows(requests);
  return (
    <>
      <h1>Tilføj lovgivningssag</h1>
      <section className="panel max-w-3xl space-y-4 p-5">
        <h2>Følg en sag</h2>
        <form action={follow} className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="identifier">Identifikator</Label>
            <Input
              id="identifier"
              name="identifier"
              required
              maxLength={400}
              placeholder="F.eks. 2023/0156(COD), COD/2023/0156, KOM(2023) 258, CELEX:52023PC0258"
              list="known"
              aria-describedby="identifier-help"
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="label">Populærtitel</Label>
            <Input
              id="label"
              name="label"
              required
              maxLength={LABEL_MAX}
              placeholder="F.eks. Udbudsforordningen"
              autoComplete="off"
              className="max-w-xs"
              aria-describedby="label-help"
            />
            <p id="label-help" className="text-sm subtle">
              Dit eget korte navn for sagen. Det vises i menuen til venstre i
              stedet for sagsnummeret. Højst {LABEL_MAX} tegn. Kan ændres under
              Indstillinger.
            </p>
          </div>
          <datalist id="known">
            {rows(known).map((c) => (
              <option key={c.case_id} value={c.case_id ?? ""}>
                {caseName(c.case_id, c.short_title)}
              </option>
            ))}
          </datalist>
          <p id="identifier-help" className="text-sm subtle">
            Interinstitutionelt sagsnummer, COM- eller KOM-nummer, CELEX-nummer
            eller et link fra EUR-Lex eller EU Law Tracker. Kendte sager føjes
            straks til dit overblik. Nye sager identificeres i Law Tracker og
            CELLAR ved den daglige indsamling omkring kl. 06 og hentes derefter
            historisk.
          </p>
          <Button className="justify-self-start">Tilføj</Button>
        </form>
        {status && (
          <p role="status" className="text-sm">
            {messages[status] ?? messages.ugyldig}
          </p>
        )}
      </section>
      <section className="panel" aria-labelledby="requests-title">
        <div className="panel-head">
          <h2 id="requests-title">Mine anmodninger</h2>
          <span className="tag">{list.length}</span>
        </div>
        {list.map((r) => (
          <div
            className="grid gap-2 border-b px-5 py-3 last:border-0 sm:grid-cols-[1fr_auto]"
            key={r.identifier}
            data-testid="request"
          >
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <strong className="font-mono text-sm">{r.identifier}</strong>
                <span className="tag">
                  {requestStatus[r.status ?? ""] ?? r.status}
                </span>
                <span className="text-xs subtle">{date(r.created_at)}</span>
              </div>
              {r.status !== "cancelled" && <Progress status={r.status} />}
              {r.case_id && (
                <p className="text-sm">
                  <Link className="textlink" href={caseUrl(r.case_id)}>
                    {r.label ||
                      caseName(r.case_id, r.case_short_title || r.case_title)}
                  </Link>{" "}
                  <span className="subtle">· {r.case_id}</span>
                </p>
              )}
              {r.status === "unidentified" && (
                <p className="text-sm subtle">
                  De officielle kilder knyttede ikke identifikatoren til præcis
                  én lovgivningsprocedure.
                </p>
              )}
              {r.status === "failed" && (
                <p className="text-sm subtle">
                  En kilde kunne ikke læses. Anmodningen forsøges automatisk
                  igen ved de næste indsamlinger.
                </p>
              )}
              {r.status === "partial" && (
                <p className="text-sm subtle">
                  Sagen er tilføjet, men mindst én kilde manglede ved den første
                  indsamling. Se sagens datakilder.
                </p>
              )}
            </div>
            <div className="flex items-start gap-2">
              {canCancel(r.status) && (
                <form action={cancelRequest}>
                  <input
                    type="hidden"
                    name="identifier"
                    value={r.identifier ?? ""}
                  />
                  <Button variant="outline" size="sm">
                    <X />
                    Annullér
                  </Button>
                </form>
              )}
              {canRetry(r.status) && (
                <form action={retryRequest}>
                  <input
                    type="hidden"
                    name="identifier"
                    value={r.identifier ?? ""}
                  />
                  <Button variant="outline" size="sm">
                    <RotateCcw />
                    Prøv igen
                  </Button>
                </form>
              )}
            </div>
          </div>
        ))}
        {!list.length && <p className="empty">Ingen anmodninger endnu.</p>}
      </section>
    </>
  );
}

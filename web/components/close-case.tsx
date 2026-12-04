"use client";

import { useState } from "react";
import { useFormStatus } from "react-dom";
import { Archive } from "lucide-react";
import { closeCase } from "@/lib/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";

function Submit({ ready, label }: { ready: boolean; label: string }) {
  const { pending } = useFormStatus();
  return (
    <Button type="submit" variant="destructive" disabled={!ready || pending}>
      {pending ? "Lukker …" : label}
    </Button>
  );
}

/** What closing does, decided by whether others follow the case (null: not known). */
function Consequences({ shared }: { shared: boolean | null }) {
  if (shared)
    return (
      <div className="space-y-2 text-sm">
        <p>
          Andre følger også sagen. Du fjerner den alene fra dit eget overblik:
          menuen, »Mine sager« og dine mails.
        </p>
        <p>
          For de andre fortsætter alt som hidtil. Sagen indsamles fortsat, og
          intet slettes. Du kan tilføje den igen senere.
        </p>
      </div>
    );
  return (
    <div className="space-y-2 text-sm">
      <p>Sagen fjernes fra dine sager.</p>
      <p>
        {shared === false
          ? "Ingen andre følger sagen. Indsamlingen stopper derfor med det samme"
          : "Følger ingen andre sagen, stopper indsamlingen med det samme"}
        , og ved næste daglige kørsel slettes sagens dokumenter, møder, tekst og
        kildebelæg for at spare plads. Dokumenter og møder, som en anden sag
        også bruger, bevares.
      </p>
      <p>
        Sletningen kan ikke fortrydes. Sagen kan tilføjes igen senere, men
        indsamles så forfra.
      </p>
    </div>
  );
}

/**
 * "Luk sag": the user types the case number to confirm; the database checks it again. When others
 * follow the case (`shared`, from monitor_case_followed_by_others), closing only removes it from the
 * user's own overview; otherwise collection stops and the next daily run deletes the case's own
 * data. `trigger` "link" is the inline variant for the reminder on an adopted case.
 */
export function CloseCase({
  id,
  name,
  shared = null,
  trigger = "button",
}: {
  id: string;
  name: string;
  shared?: boolean | null;
  trigger?: "button" | "link";
}) {
  const [typed, setTyped] = useState("");
  const ready = typed.trim() === id;
  return (
    <AlertDialog onOpenChange={(open) => !open && setTyped("")}>
      <AlertDialogTrigger asChild>
        {trigger === "link" ? (
          <button
            type="button"
            className="font-medium text-brand underline-offset-2 hover:underline"
          >
            Luk sagen
          </button>
        ) : (
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-md border border-input px-3 py-2 text-[13px] whitespace-nowrap hover:bg-surface-hover"
          >
            <Archive className="size-3.5" aria-hidden="true" />
            Luk sag
          </button>
        )}
      </AlertDialogTrigger>
      <AlertDialogContent>
        <form action={closeCase} className="grid gap-4">
          <AlertDialogHeader>
            <AlertDialogTitle>
              {shared
                ? "Fjern " + name + " fra dit overblik?"
                : "Luk sagen " + name + "?"}
            </AlertDialogTitle>
            <AlertDialogDescription asChild>
              <Consequences shared={shared} />
            </AlertDialogDescription>
          </AlertDialogHeader>
          <input type="hidden" name="case_id" value={id} />
          <div className="grid gap-1.5">
            <Label htmlFor={"close-confirmation-" + trigger}>
              Skriv sagsnummeret <span className="font-mono">{id}</span> for at
              bekræfte
            </Label>
            <Input
              id={"close-confirmation-" + trigger}
              name="confirmation"
              autoComplete="off"
              spellCheck={false}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              className="font-mono"
            />
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel type="button">Annullér</AlertDialogCancel>
            <Submit
              ready={ready}
              label={shared ? "Fjern fra mit overblik" : "Luk sag"}
            />
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  );
}

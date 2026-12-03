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

function Submit({ ready }: { ready: boolean }) {
  const { pending } = useFormStatus();
  return (
    <Button type="submit" variant="destructive" disabled={!ready || pending}>
      {pending ? "Lukker …" : "Luk sag"}
    </Button>
  );
}

/**
 * "Luk sag": the user types the case number to confirm; the database checks it again. When nobody else
 * follows the case, collection stops and the next daily run deletes the case's own data.
 */
export function CloseCase({ id, name }: { id: string; name: string }) {
  const [typed, setTyped] = useState("");
  const ready = typed.trim() === id;
  return (
    <AlertDialog onOpenChange={(open) => !open && setTyped("")}>
      <AlertDialogTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1.5 rounded-md border border-input px-3 py-2 text-[13px] whitespace-nowrap hover:bg-surface-hover"
        >
          <Archive className="size-3.5" aria-hidden="true" />
          Luk sag
        </button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <form action={closeCase} className="grid gap-4">
          <AlertDialogHeader>
            <AlertDialogTitle>Luk sagen {name}?</AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="space-y-2 text-sm">
                <p>Sagen fjernes fra dine sager.</p>
                <p>
                  Følger ingen andre sagen, stopper indsamlingen med det samme,
                  og ved næste daglige kørsel slettes sagens dokumenter, møder,
                  tekst og kildebelæg for at spare plads. Dokumenter og møder,
                  som en anden sag også bruger, bevares.
                </p>
                <p>
                  Sletningen kan ikke fortrydes. Sagen kan tilføjes igen senere,
                  men indsamles så forfra.
                </p>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <input type="hidden" name="case_id" value={id} />
          <div className="grid gap-1.5">
            <Label htmlFor="close-confirmation">
              Skriv sagsnummeret <span className="font-mono">{id}</span> for at
              bekræfte
            </Label>
            <Input
              id="close-confirmation"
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
            <Submit ready={ready} />
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  );
}

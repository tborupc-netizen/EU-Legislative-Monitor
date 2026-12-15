"use client";

import { useActionState, useEffect, useRef } from "react";
import Link from "next/link";

import { setPassword } from "@/app/konto/actions";
import { Button } from "@/components/ui/button";

export function PasswordForm() {
  const link = useRef<URLSearchParams>(null);
  const [message, action, pending] = useActionState(setPassword, "");

  useEffect(() => {
    // Keep the one-time token out of HTTP URLs, history and persistent storage.
    if (!link.current) link.current = new URLSearchParams(location.hash.slice(1));
    if (location.hash) history.replaceState(history.state, "", location.pathname);
  }, []);

  function submit(form: FormData) {
    form.set("type", link.current?.get("type") ?? "");
    form.set("token_hash", link.current?.get("token_hash") ?? "");
    action(form);
  }

  return (
    <form action={submit} className="grid gap-4">
      <label className="field">
        Ny adgangskode
        <input type="password" name="password" autoComplete="new-password" minLength={12} maxLength={72} required />
      </label>
      <label className="field">
        Gentag adgangskode
        <input type="password" name="confirmation" autoComplete="new-password" minLength={12} maxLength={72} required />
      </label>
      {message && (
        <div className="space-y-2 text-sm">
          <p role="alert">{message}</p>
          <Link className="underline" href="/konto/glemt">Bed om et nulstillingslink</Link>
        </div>
      )}
      <Button disabled={pending}>Gem adgangskode</Button>
    </form>
  );
}

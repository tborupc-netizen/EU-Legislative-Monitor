"use server";

import { redirect } from "next/navigation";

import { accountEmailClient } from "@/lib/account-email";

export async function requestPasswordReset(form: FormData) {
  const auth = accountEmailClient();
  if (!auth) redirect("/konto/glemt");
  const email = form.get("email");
  if (typeof email === "string" && email.length <= 254 && email.trim()) {
    await auth.auth.resetPasswordForEmail(email.trim());
  }
  // Give the same response for unknown, throttled and existing addresses.
  redirect("/konto/glemt?status=anmodet");
}

export async function setPassword(_previous: string, form: FormData): Promise<string> {
  const auth = accountEmailClient();
  if (!auth) return "Adgang via e-maillink er endnu ikke aktiveret.";

  const type = form.get("type");
  const tokenHash = form.get("token_hash");
  const password = form.get("password");
  if ((type !== "invite" && type !== "recovery") ||
      typeof tokenHash !== "string" || !/^[A-Za-z0-9_-]{16,256}$/.test(tokenHash)) {
    return "Linket er ugyldigt. Bed om et nyt link.";
  }
  if (typeof password !== "string" || password.length < 12 ||
      new TextEncoder().encode(password).length > 72 ||
      password !== form.get("confirmation")) {
    return "Brug mindst 12 tegn og højst 72 bytes. De to adgangskoder skal være ens.";
  }

  const verified = await auth.auth.verifyOtp({ type, token_hash: tokenHash });
  if (verified.error || !verified.data.session || !verified.data.user?.email_confirmed_at) {
    return "Linket er udløbet eller allerede brugt. Bed om et nyt link.";
  }

  const updated = await auth.auth.updateUser({ password });
  if (updated.error) {
    await auth.auth.signOut({ scope: "local" });
    return "Adgangskoden kunne ikke gemmes. Bed om et nyt nulstillingslink og prøv igen.";
  }
  // Password recovery revokes refresh sessions across the shared identity.
  const logout = await auth.auth.signOut({ scope: type === "recovery" ? "global" : "local" });
  if (logout.error) {
    return "Adgangskoden er gemt. Log ind med den nye kode. Tidligere sessioner kunne ikke afsluttes.";
  }
  redirect("/login?status=adgangskode");
}

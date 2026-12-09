import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { sessionClient } from "@/lib/server";
import { Button } from "@/components/ui/button";
import { Landmark } from "lucide-react";
async function login(form: FormData) {
  "use server";
  const db = await sessionClient();
  const { error } = await db.auth.signInWithPassword({
    email: String(form.get("email")),
    password: String(form.get("password")),
  });
  // A new identity must never see pages cached in this tab for a previous one.
  if (!error) revalidatePath("/", "layout");
  redirect(error ? "/login?fejl=1" : "/");
}
export default async function Login({
  searchParams,
}: {
  searchParams: Promise<{ fejl?: string }>;
}) {
  return (
    <main className="grid min-h-svh place-items-center bg-sidebar px-5">
      <section className="panel w-full max-w-sm p-7">
        <Landmark className="mb-5 size-8 rounded-lg bg-brand-mark p-1.5 text-white" />
        <p className="section-label">EU Legislative Monitor</p>
        <h1 className="mb-6 mt-1">Log ind</h1>
        <form action={login} className="grid gap-4">
          <label className="field">
            E-mail
            <input name="email" type="email" required autoComplete="username" />
          </label>
          <label className="field">
            Adgangskode
            <input
              name="password"
              type="password"
              required
              autoComplete="current-password"
            />
          </label>
          {(await searchParams).fejl && (
            <p role="alert">Login mislykkedes. Kontrollér dine oplysninger.</p>
          )}
          <Button>Log ind</Button>
        </form>
      </section>
    </main>
  );
}

import Link from "next/link";
import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { sessionClient } from "@/lib/server";
import { Button } from "@/components/ui/button";
import { BrandTile } from "@/components/brand-mark";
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
  searchParams: Promise<{ fejl?: string; status?: string }>;
}) {
  const { fejl, status } = await searchParams;
  return (
    <main className="grid min-h-svh place-items-center bg-sidebar px-5">
      <section className="panel w-full max-w-sm p-7">
        <BrandTile className="mb-5" />
        <p className="section-label">TrackEU</p>
        <h1 className="mb-6 mt-1">Log ind</h1>
        {status === "adgangskode" && (
          <p role="status" className="mb-4 text-sm">Adgangskoden er gemt. Du kan nu logge ind.</p>
        )}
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
          {fejl && (
            <p role="alert">Login mislykkedes. Kontrollér dine oplysninger.</p>
          )}
          <Button>Log ind</Button>
        </form>
        <div className="mt-4 grid gap-2 text-sm">
          <Link className="underline" href="/konto/glemt">Glemt adgangskode</Link>
          <Link className="underline" href="/konto/opret">Opret bruger med invitation</Link>
        </div>
      </section>
    </main>
  );
}

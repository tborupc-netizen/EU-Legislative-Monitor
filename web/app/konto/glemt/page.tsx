import { requestPasswordReset } from "@/app/konto/actions";
import { AccountPanel } from "@/components/account-panel";
import { Button } from "@/components/ui/button";

export default async function ForgotPassword({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const { status } = await searchParams;
  return (
    <AccountPanel title="Glemt adgangskode">
      {process.env.ACCOUNT_EMAIL_LINKS_ENABLED !== "1" ? (
        <p className="text-sm">Nulstilling via e-mail er endnu ikke aktiveret. Kontakt produktejeren.</p>
      ) : status === "anmodet" ? (
        <p role="status" className="text-sm">Hvis der findes en konto med den e-mail, modtager du et nulstillingslink.</p>
      ) : (
        <form action={requestPasswordReset} className="grid gap-4">
          <label className="field">
            E-mail
            <input name="email" type="email" autoComplete="email" maxLength={254} required />
          </label>
          <Button>Send nulstillingslink</Button>
        </form>
      )}
    </AccountPanel>
  );
}

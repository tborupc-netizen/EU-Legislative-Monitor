import { AccountPanel } from "@/components/account-panel";
import { PasswordForm } from "./password-form";

export default function PasswordPage() {
  return (
    <AccountPanel title="Vælg en adgangskode">
      {process.env.ACCOUNT_EMAIL_LINKS_ENABLED === "1" ? <PasswordForm /> : (
        <p className="text-sm">Adgang via e-maillink er endnu ikke aktiveret. Kontakt produktejeren.</p>
      )}
    </AccountPanel>
  );
}

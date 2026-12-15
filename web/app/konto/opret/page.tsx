import { AccountPanel } from "@/components/account-panel";

export default function Register() {
  return (
    <AccountPanel title="Opret bruger med invitation">
      <p className="text-sm">Bed produktejeren om en invitation. Åbn linket i invitationen,
        og vælg en adgangskode for at bekræfte din e-mail og aktivere kontoen.</p>
      <p className="text-sm">Din konto kan bruges i TrackEU, NextEU og HvemSigerEU.</p>
    </AccountPanel>
  );
}

import { Button } from "@/components/ui/button";
import { logout } from "@/lib/actions";
import { session } from "@/lib/server";

export default async function Account() {
  const { user } = await session();
  return (
    <section className="panel space-y-4 p-5">
      <h1>Min konto</h1>
      <dl className="grid gap-2 text-sm">
        <div><dt className="font-medium">E-mail</dt><dd className="break-all">{user.email}</dd></div>
        <div><dt className="font-medium">Fælles bruger-id</dt><dd className="break-all">{user.id}</dd></div>
      </dl>
      <form action={logout}><Button variant="outline">Log ud</Button></form>
    </section>
  );
}

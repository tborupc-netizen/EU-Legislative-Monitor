"use server";
import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { getClient } from "./server";
export async function logout() {
  const db = await getClient();
  const { error } = await db.auth.signOut();
  if (error) throw Error("Kunne ikke afslutte sessionen");
  redirect("/login");
}
export async function follow(form: FormData) {
  const db = await getClient();
  let value = String(form.get("identifier") ?? "").trim();
  if (value.startsWith("https://")) {
    try {
      const u = new URL(value);
      if (
        u.hostname !== "eur-lex.europa.eu" ||
        u.port ||
        u.username ||
        u.password
      )
        throw Error();
      const celex = u.searchParams.get("uri")?.match(/^CELEX:([0-9A-Z()]+)$/i);
      const proc = u.pathname.match(
        /^\/procedure\/[A-Za-z]{2}\/([0-9]{4}_[0-9]+)\/?$/,
      );
      if (!celex && !proc) throw Error();
      value = celex?.[1] ?? proc![1];
    } catch {
      redirect("/tilfoej?status=ugyldig");
    }
  }
  const { data, error } = await db.rpc("monitor_follow_or_request", {
    p_identifier: value,
  });
  if (error) redirect("/tilfoej?status=ugyldig");
  revalidatePath("/", "layout");
  redirect("/tilfoej?status=" + encodeURIComponent(String(data)));
}
export async function settings(form: FormData) {
  const db = await getClient();
  const id = String(form.get("case_id"));
  const languages = form.getAll("language").map(String);
  if (!languages.length) redirect("/indstillinger?status=sprog");
  const { error } = await db
    .from("monitor_watches")
    .update({ active: form.has("active"), languages })
    .eq("case_id", id);
  if (error) throw Error("Indstillingerne kunne ikke gemmes");
  revalidatePath("/", "layout");
  redirect("/indstillinger?status=gemt");
}

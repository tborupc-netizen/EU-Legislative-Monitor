"use server";
import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { START_CASE, cleanLabel } from "./format";
import { getClient, session } from "./server";
import { eventCategories } from "./requests";

export async function logout() {
  const db = await getClient();
  const { error } = await db.auth.signOut({ scope: "local" });
  if (error) throw Error("Kunne ikke afslutte sessionen");
  // Clears the tab's client router cache, so no private page survives the logout.
  revalidatePath("/", "layout");
  redirect("/login");
}

/** The database parses and validates the identifier. The web server never fetches it. */
export async function follow(form: FormData) {
  const db = await getClient();
  const value = String(form.get("identifier") ?? "")
    .trim()
    .slice(0, 400);
  if (!value) redirect("/tilfoej?status=ugyldig");
  // The populærtitel shown in the sidebar. The database checks the length again.
  const label = cleanLabel(form.get("label"));
  if (!label) redirect("/tilfoej?status=titel");
  const { data, error } = await db.rpc("monitor_follow_or_request", {
    p_identifier: value,
    p_label: label,
  });
  if (error)
    redirect(
      "/tilfoej?status=" +
        (error.message.includes("Højst")
          ? "graense"
          : error.message.includes("Populærtitlen")
            ? "titel"
            : "ugyldig"),
    );
  revalidatePath("/", "layout");
  redirect("/tilfoej?status=" + encodeURIComponent(String(data)));
}

function identifier(form: FormData) {
  return String(form.get("identifier") ?? "").slice(0, 64);
}

export async function cancelRequest(form: FormData) {
  const db = await getClient();
  const { error } = await db.rpc("monitor_cancel_request", {
    p_identifier: identifier(form),
  });
  revalidatePath("/", "layout");
  redirect("/tilfoej?status=" + (error ? "kan-ikke-annulleres" : "annulleret"));
}

export async function retryRequest(form: FormData) {
  const db = await getClient();
  const { error } = await db.rpc("monitor_retry_request", {
    p_identifier: identifier(form),
  });
  revalidatePath("/", "layout");
  redirect("/tilfoej?status=" + (error ? "vent" : "genforsoeg"));
}

export async function settings(form: FormData) {
  const db = await getClient();
  const id = String(form.get("case_id"));
  const languages = form
    .getAll("language")
    .map(String)
    .filter((l) => l === "da" || l === "en");
  const events = form
    .getAll("event")
    .map(String)
    .filter((e) => Object.hasOwn(eventCategories, e));
  const label = cleanLabel(form.get("label"));
  if (label === undefined) redirect("/indstillinger?status=titel");
  if (!languages.length) redirect("/indstillinger?status=sprog");
  if (!events.length) redirect("/indstillinger?status=haendelser");
  const { error } = await db
    .from("monitor_watches")
    .update({
      active: form.has("active"),
      email: form.has("email"),
      // Empty removes the populærtitel; the sidebar then shows the case's usual name.
      label,
      languages,
      // An empty list means every category, also categories added later.
      event_types:
        events.length === Object.keys(eventCategories).length ? [] : events,
    })
    .eq("case_id", id);
  if (error) throw Error("Indstillingerne kunne ikke gemmes");
  revalidatePath("/", "layout");
  redirect("/indstillinger?status=gemt");
}

export async function mailSettings(form: FormData) {
  const { db, user } = await session();
  const { error } = await db
    .from("monitor_notification_settings")
    .upsert(
      { user_id: user.id, email_enabled: form.has("email_enabled") },
      { onConflict: "user_id" },
    );
  if (error) throw Error("Mailindstillingen kunne ikke gemmes");
  revalidatePath("/indstillinger");
  redirect("/indstillinger?status=gemt");
}

/** The case the app opens on. Stored per browser in a cookie; the case must be one the user follows. */
export async function setStartCase(form: FormData) {
  await session();
  const id = String(form.get("case_id") ?? "");
  const jar = await cookies();
  if (form.get("clear") === "1") jar.delete(START_CASE);
  else if (/^[0-9]{4}\/[0-9]{4}\([A-Z]{2,5}\)$/.test(id))
    jar.set(START_CASE, id, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: 60 * 60 * 24 * 365,
    });
  revalidatePath("/", "layout");
}

/**
 * "Luk sag". The database checks the typed case number again and that the user follows the case.
 * When nobody else follows it, collection stops and the next daily run deletes the case's own data.
 */
export async function closeCase(form: FormData) {
  const db = await getClient();
  const id = String(form.get("case_id") ?? "");
  const confirmation = String(form.get("confirmation") ?? "").slice(0, 64);
  if (!/^[0-9]{4}\/[0-9]{4}\([A-Z]{2,5}\)$/.test(id)) redirect("/sager");
  const { data, error } = await db.rpc("monitor_close_case", {
    p_case: id,
    p_confirmation: confirmation,
  });
  if (error)
    redirect(
      "/sag/" +
        encodeURIComponent(id) +
        "?luk=" +
        (error.message.includes("følger ikke") ? "foelger-ikke" : "bekraeft"),
    );
  const jar = await cookies();
  if (jar.get(START_CASE)?.value === id) jar.delete(START_CASE);
  revalidatePath("/", "layout");
  redirect(
    "/sager?lukket=" +
      encodeURIComponent(id) +
      "&s=" +
      (data === "closing" ? "slettes" : "fjernet"),
  );
}

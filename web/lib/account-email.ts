import "server-only";
import { createClient } from "@supabase/supabase-js";

export function accountEmailClient() {
  if (process.env.ACCOUNT_EMAIL_LINKS_ENABLED !== "1") return null;
  // This client handles one email operation. It never writes to the app's
  // session cookie, including when someone opens a link while signed in.
  return createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    { auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false } },
  );
}

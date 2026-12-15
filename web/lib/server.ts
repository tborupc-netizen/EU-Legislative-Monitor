import "server-only";
import { cookies } from "next/headers";
import { cache } from "react";
import { redirect } from "next/navigation";
import { createServerClient } from "@supabase/ssr";
import type { Database } from "./database.types";
export async function sessionClient() {
  const jar = await cookies();
  return createServerClient<Database>(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookieOptions: {
        httpOnly: true,
        sameSite: "lax",
        secure: process.env.NODE_ENV === "production",
      },
      cookies: {
        getAll: () => jar.getAll(),
        setAll(values) {
          try {
            for (const { name, value, options } of values)
              jar.set(name, value, options);
          } catch {
            /* Server components can only read cookies. The proxy refreshes the session. */
          }
        },
      },
    },
  );
}
/**
 * Verified identity for this request. getClaims() checks the access token's signature against the
 * project's public signing keys (cached per server instance) and expiry, without a network call to
 * the Auth server when the project uses asymmetric keys. With a symmetric legacy secret it falls
 * back to a server check like getUser(). Never trust getSession() on the server.
 * React's cache() shares the result between the layout and the page of one request only.
 */
export const optionalSession = cache(async () => {
  const db = await sessionClient();
  const { data, error } = await db.auth.getClaims();
  const claims = data?.claims;
  if (error || !claims?.sub) return null;
  return {
    db,
    user: {
      id: claims.sub,
      email: typeof claims.email === "string" ? claims.email : null,
    },
  };
});
export async function session() {
  const identity = await optionalSession();
  if (!identity) redirect("/login");
  return identity;
}
export const getClient = async () => (await session()).db;

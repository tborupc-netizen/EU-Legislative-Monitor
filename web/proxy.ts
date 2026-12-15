import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

const publicAccountPaths = new Set([
  "/login",
  "/konto/opret",
  "/konto/glemt",
  "/konto/adgangskode",
]);
/**
 * Refreshes the session cookies and redirects anonymous requests to /login. getClaims() verifies
 * the token's signature and expiry; with asymmetric signing keys it needs no Auth round trip.
 * Pages verify the session again themselves, so this proxy is not the only check.
 */
export async function proxy(req: NextRequest) {
  let res = NextResponse.next({ request: req });
  const path = req.nextUrl.pathname;
  if (publicAccountPaths.has(path) && path !== "/login") {
    res.headers.set("Cache-Control", "private, no-store");
    res.headers.set("Referrer-Policy", "no-referrer");
    return res;
  }
  const db = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookieOptions: {
        httpOnly: true,
        sameSite: "lax",
        secure: process.env.NODE_ENV === "production",
      },
      cookies: {
        getAll: () => req.cookies.getAll(),
        setAll(values, headers) {
          for (const c of values) req.cookies.set(c.name, c.value);
          res = NextResponse.next({ request: req });
          for (const c of values) res.cookies.set(c.name, c.value, c.options);
          for (const [name, value] of Object.entries(headers)) res.headers.set(name, value);
        },
      },
    },
  );
  const { data } = await db.auth.getClaims();
  // Only reads of the homepage are public. Other paths keep their exact allowlist.
  const publicHome = path === "/" && (req.method === "GET" || req.method === "HEAD");
  if (!data?.claims?.sub && !publicHome && !publicAccountPaths.has(path)) {
    const login = NextResponse.redirect(new URL("/login", req.url));
    for (const c of res.cookies.getAll()) login.cookies.set(c);
    login.headers.set("Cache-Control", "private, no-store");
    return login;
  }
  res.headers.set("Cache-Control", "private, no-store");
  return res;
}
export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|icon.svg).*)"],
};

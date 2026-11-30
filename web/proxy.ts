import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
export async function proxy(req: NextRequest) {
  let res = NextResponse.next({ request: req });
  const db = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookies: {
        getAll: () => req.cookies.getAll(),
        setAll(values) {
          for (const c of values) req.cookies.set(c.name, c.value);
          res = NextResponse.next({ request: req });
          for (const c of values) res.cookies.set(c.name, c.value, c.options);
        },
      },
    },
  );
  const {
    data: { user },
  } = await db.auth.getUser();
  if (!user && req.nextUrl.pathname != "/login") {
    const login = NextResponse.redirect(new URL("/login", req.url));
    for (const c of res.cookies.getAll()) login.cookies.set(c);
    return login;
  }
  return res;
}
export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|icon.svg).*)"],
};

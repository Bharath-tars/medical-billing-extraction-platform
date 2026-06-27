import { NextRequest, NextResponse } from "next/server";
import { getSessionCookie } from "better-auth/cookies";

/**
 * Optimistic route protection. Checks only for the presence of the session cookie at the
 * edge (no DB call); the real session validation happens server-side in the page/proxy via
 * `auth.api.getSession`. Unauthenticated visitors to protected areas are sent to /login.
 */
const PROTECTED_PREFIXES = ["/dashboard", "/jobs", "/upload"];

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const isProtected = PROTECTED_PREFIXES.some(
    (p) => pathname === p || pathname.startsWith(`${p}/`),
  );
  if (!isProtected) return NextResponse.next();

  const sessionCookie = getSessionCookie(request, { cookiePrefix: "billing" });
  if (!sessionCookie) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*", "/jobs/:path*", "/upload/:path*"],
};

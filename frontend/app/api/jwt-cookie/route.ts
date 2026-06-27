import { NextResponse } from "next/server";
import { cookies, headers } from "next/headers";

import { auth } from "@/lib/auth";

const isProd = process.env.NODE_ENV === "production";

/**
 * Mints the Better Auth JWT for the current session (via the jwt plugin's `getToken`
 * endpoint) and stores it in an httpOnly `billing.jwt` cookie. The browser then sends that
 * cookie to the FastAPI backend, which verifies it against the published JWKS.
 *
 * Called right after sign-in/up and whenever the API returns 401 (cookie missing or expired).
 * Keeping the JWT httpOnly means it is never exposed to client-side JS (XSS-safe), which is
 * important because the backend's RLS isolation hinges on the integrity of this token.
 */
export async function GET() {
  try {
    const { token } = await auth.api.getToken({ headers: await headers() });
    const jar = await cookies();
    jar.set("billing.jwt", token, {
      httpOnly: true,
      sameSite: "lax",
      secure: isProd,
      path: "/",
      maxAge: 60 * 60,
    });
    return new NextResponse(null, { status: 204 });
  } catch {
    // No active session — nothing to mint.
    return new NextResponse(null, { status: 401 });
  }
}

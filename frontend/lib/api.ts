import "server-only";

import { headers } from "next/headers";

import { auth } from "@/lib/auth";

/**
 * Server-side session helper.
 *
 * Used only for the auth gate (redirect) in server components. All backend data fetching now
 * happens in the browser against FastAPI directly — see `lib/api-client.ts`.
 */
export async function getServerSession() {
  return auth.api.getSession({ headers: await headers() });
}

"use client";

import { createAuthClient } from "better-auth/react";
import { jwtClient } from "better-auth/client/plugins";

/**
 * Better Auth browser client. Talks to this app's own `/api/auth/*` routes (same origin); the
 * session stays in an httpOnly cookie. The `jwtClient` plugin lets the browser request a fresh
 * JWT (`authClient.token()` / `getSession`), which the server hook stores in the `billing.jwt`
 * cookie that is then presented to the FastAPI backend.
 */
export const authClient = createAuthClient({
  plugins: [jwtClient()],
});

export const { signIn, signUp, signOut, useSession } = authClient;

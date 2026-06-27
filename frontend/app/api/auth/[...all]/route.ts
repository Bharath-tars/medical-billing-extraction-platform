import { toNextJsHandler } from "better-auth/next-js";

import { auth } from "@/lib/auth";

// Better Auth mounts sign-up, sign-in, sign-out, session, etc. under /api/auth/*.
export const { GET, POST } = toNextJsHandler(auth);

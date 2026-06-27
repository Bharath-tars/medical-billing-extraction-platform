import { betterAuth } from "better-auth";
import { jwt } from "better-auth/plugins";
import { Pool } from "pg";
import {
  randomBytes,
  scrypt as nodeScrypt,
  timingSafeEqual,
  type ScryptOptions,
} from "node:crypto";

/**
 * Fast password hashing.
 *
 * Better Auth's DEFAULT hasher is a PURE-JS scrypt (`@noble/hashes`, N=16384/r=16) that runs
 * single-threaded on the event loop and makes each sign-in/up cost ~1s+ in dev. We swap it for
 * Node's NATIVE `crypto.scrypt` (C++ binding on the libuv threadpool, non-blocking): same
 * algorithm, standard cost (N=16384/r=8/p=1, ~16MB), but ~10x faster (~50-100ms).
 *
 * NOTE: this changes the stored hash format, so accounts created under the old hasher must be
 * re-registered (fine here — local dev with no real users). Stored as `salt:derivedKey` hex.
 */
const SCRYPT: ScryptOptions = { N: 16384, r: 8, p: 1 };
const KEY_LEN = 64;

// promisify drops the options overload's typing, so wrap scrypt by hand.
function deriveKey(password: string, salt: string): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    nodeScrypt(password.normalize("NFKC"), salt, KEY_LEN, SCRYPT, (err, key) => {
      if (err) reject(err);
      else resolve(key);
    });
  });
}

async function hashPassword(password: string): Promise<string> {
  const salt = randomBytes(16).toString("hex");
  const key = await deriveKey(password, salt);
  return `${salt}:${key.toString("hex")}`;
}

async function verifyPassword({
  hash,
  password,
}: {
  hash: string;
  password: string;
}): Promise<boolean> {
  const [salt, key] = hash.split(":");
  if (!salt || !key) return false;
  const derived = await deriveKey(password, salt);
  const stored = Buffer.from(key, "hex");
  return stored.length === derived.length && timingSafeEqual(stored, derived);
}

/**
 * Better Auth server instance — the single source of truth for sessions.
 *
 * The Next.js app owns authentication end to end: email/password sign-up and sign-in, and
 * httpOnly session cookies. Auth tables live in Postgres (the built-in Kysely adapter over a
 * `pg` Pool), migrated via the Better Auth CLI (`npm run auth:migrate`).
 *
 * The `jwt` plugin additionally issues a short-lived, asymmetrically-signed (EdDSA) JWT whose
 * `sub` is the user id and publishes its public keys at `/api/auth/jwks`. The browser sends
 * this JWT to the FastAPI backend directly (no BFF); the API verifies it against the JWKS.
 * The JWT is delivered to the browser as an httpOnly `billing.jwt` cookie by the
 * `/api/jwt-cookie` route (which calls `auth.api.getToken`), so it is never readable by
 * client JS.
 *
 * This module is server-only. The `pg` Pool must never be imported into client code.
 */
export const auth = betterAuth({
  database: new Pool({
    connectionString: process.env.DATABASE_URL,
  }),
  emailAndPassword: {
    enabled: true,
    // Keep the local flow frictionless for the assignment; no email round-trip.
    requireEmailVerification: false,
    minPasswordLength: 8,
    // Native scrypt (see above) — ~10x faster sign-in/up than the pure-JS default.
    password: {
      hash: hashPassword,
      verify: verifyPassword,
    },
  },
  secret: process.env.BETTER_AUTH_SECRET,
  baseURL: process.env.BETTER_AUTH_URL,
  session: {
    // 7-day rolling session; refreshed when the user is active.
    expiresIn: 60 * 60 * 24 * 7,
    updateAge: 60 * 60 * 24,
  },
  advanced: {
    // Allow the optimistic middleware cookie check to find the session cookie.
    // Must stay in sync with the cookiePrefix in middleware.ts.
    cookiePrefix: "billing",
  },
  plugins: [
    jwt({
      jwt: {
        // 1-hour token; the browser re-mints via /api/jwt-cookie when the API returns 401.
        expirationTime: "1h",
      },
    }),
  ],
});

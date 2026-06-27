# Frontend — Next.js web app

The user-facing web application for the Medical Billing Extraction Platform: sign up / sign in
(Better Auth), upload medical-billing PDFs, and view your own jobs and extracted results with
live status — scoped strictly to your account by the database's Row-Level Security policies.

## Stack
- **Next.js 15** (App Router, React 19, Turbopack) + **TypeScript**.
- **Better Auth** — email/password sessions stored in Postgres, plus a JWT plugin that mints the
  `httpOnly` token the browser presents to the FastAPI API.
- **shadcn/ui + Tailwind CSS** for a clean, legible UI.
- **Server-Sent Events** for live job status, consumed through one shared `EventSource` and an
  external store (`useSyncExternalStore`) so a status change re-renders only the affected row.

## Structure
```
app/
  (app)/            authenticated route group (shared layout: auth gate, header, live provider)
    dashboard/      stats + recent jobs
    jobs/           job list (status filter) + jobs/[id] detail (records, flagged, metrics)
    upload/         PDF upload + bypass-cache toggle
  login/ signup/    public auth screens
  api/
    auth/[...all]/  Better Auth handler
    jwt-cookie/     mints the httpOnly API JWT cookie after sign-in
components/          feature components + shadcn/ui primitives
lib/                api client, auth client, live-jobs store, formatters, types
middleware.ts       optimistic route protection at the edge
```

## How it talks to the backend
The browser calls the FastAPI API **directly** for REST and SSE with `credentials: include`;
Next.js is the renderer, auth gate, and JWT-cookie minter — **not** a data proxy. On a `401` the
client re-mints the JWT cookie (`/api/jwt-cookie`) and retries once. `API_BASE_URL` is read at
**request time** on the server (no `NEXT_PUBLIC_*` for environment-varying values), defaulting to
`http://localhost:8000`. Architecture detail is in [`../docs/frontend.md`](../docs/frontend.md).

## Run
```bash
pnpm install
pnpm dev          # http://localhost:3000 (expects the API at http://localhost:8000)
pnpm build        # production build
pnpm gen:api      # regenerate lib/api-schema.ts from the running API's OpenAPI
pnpm auth:migrate # apply Better Auth's user/session/account/verification/jwks tables
```
For the full stack, prefer `docker compose up` (or `bash setup.sh` for the native path) from the
repo root — see the root [`README.md`](../README.md).

## Environment
Repo-root `.env` / `.env.local`: `BETTER_AUTH_SECRET`, `BETTER_AUTH_URL`, `API_BASE_URL`,
`DATABASE_URL`. Secrets stay server-side and never enter the client bundle.

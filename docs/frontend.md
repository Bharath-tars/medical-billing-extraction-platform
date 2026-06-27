# Frontend Implementation

The web app for the Medical Billing Extraction Platform: a Next.js 15 (App Router, React 19)
dashboard for uploading billing PDFs and watching extraction jobs progress **live**. This
document covers the architecture, the live-update model, and the UX scaffolding
(loading/error/not-found), with flow diagrams.

---

## 1. Tech stack

| Concern | Choice |
| --- | --- |
| Framework | Next.js 15.5 (App Router, React Server Components) |
| Language | TypeScript (strict) |
| UI | shadcn/ui + Tailwind, `lucide-react` icons, `sonner` toasts |
| Auth | Better Auth (session cookie + JWT plugin) |
| Live updates | Server-Sent Events (`EventSource`) over a single connection |
| Data | Browser → FastAPI **directly** (no BFF), `credentials: include` |
| Package manager | pnpm |

**Design principle:** the browser talks to FastAPI directly for both REST and SSE. Next.js is
used only for rendering, the auth gate, and minting the API token — it is *not* a data proxy.

---

## 2. Route structure

Routes are split into a public auth area and an authenticated `(app)` route group. The
`(app)` group adds no URL segment — it exists purely to share one layout (the auth gate +
header + live SSE provider) across every signed-in page.

```
app/
├── layout.tsx                  # Root <html>/<body>, fonts, <Toaster>
├── page.tsx                    # "/"  → redirects to /dashboard or /login (force-dynamic)
├── loading.tsx                 # Root Suspense fallback (spinner)
├── error.tsx                   # Route-level error boundary (reset button)
├── global-error.tsx            # Fallback for errors thrown in the root layout itself
├── not-found.tsx               # 404 page
│
├── login/ · signup/            # Public auth pages (outside the (app) gate)
│
├── (app)/                      # ── Authenticated shell (route group, no URL segment) ──
│   ├── layout.tsx              # Auth gate (redirect) + <AppHeader> + <LiveJobsProvider>
│   ├── dashboard/              # "/dashboard"  – overview: stats + recent jobs
│   │   ├── page.tsx · dashboard-view.tsx · loading.tsx
│   ├── jobs/                   # "/jobs"       – full live table + filters
│   │   ├── page.tsx · jobs-view.tsx · loading.tsx
│   │   └── [id]/               # "/jobs/:id"   – live job detail
│   │       ├── page.tsx · job-detail.tsx · loading.tsx
│   └── upload/                 # "/upload"     – upload form
│       ├── page.tsx · upload-view.tsx · loading.tsx
│
└── api/
    ├── auth/[...all]/          # Better Auth handler
    └── jwt-cookie/             # Mints the httpOnly billing.jwt cookie for the API
```

Each `page.tsx` is a thin server component (metadata + render); the interactive logic lives in
a co-located client `*-view.tsx`. Middleware (`middleware.ts`) optimistically guards
`/dashboard`, `/jobs`, and `/upload` at the edge by checking for the session cookie before the
page renders.

```mermaid
graph TD
    Root["/"] -->|has session| Dash["/dashboard"]
    Root -->|no session| Login["/login"]
    subgraph public[Public]
      Login
      Signup["/signup"]
    end
    subgraph gated["(app) group — auth gate + AppHeader + LiveJobsProvider"]
      Dash
      Jobs["/jobs"]
      JobDetail["/jobs/:id"]
      Upload["/upload"]
    end
    Dash -->|View all| Jobs
    Dash -->|New upload| Upload
    Jobs --> JobDetail
    Upload -->|on success| JobDetail
```

---

## 3. Authentication & identity flow

Better Auth owns the user session (cookie prefix `billing.`). The FastAPI backend, however,
authenticates each request with a **short-lived JWT** verified against Better Auth's published
JWKS. The frontend bridges the two: after sign-in (and whenever the API returns `401`) it asks
its own `/api/jwt-cookie` route to mint that JWT and store it in an **httpOnly** `billing.jwt`
cookie. Keeping the token httpOnly means client JS never sees it (XSS-safe) — which matters
because the backend's per-user Row-Level Security hinges on the token's integrity.

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as Next.js (/api/jwt-cookie)
    participant A as FastAPI
    participant J as JWKS (/api/auth/jwks)

    B->>N: sign in (Better Auth) → session cookie
    B->>N: GET /api/jwt-cookie
    N->>N: auth.api.getToken(session)
    N-->>B: Set-Cookie billing.jwt (httpOnly, 1h)
    B->>A: GET /jobs/  (cookie: billing.jwt)
    A->>J: fetch JWKS, verify JWT
    A->>A: SET LOCAL app.user_id (RLS scope)
    A-->>B: caller's jobs only
    Note over B,A: On 401 the api-client re-mints the cookie and retries once
```

`lib/api-client.ts` centralises this: every request runs through `request()`, which on a
`401` calls `refreshJwtCookie()` (hits `/api/jwt-cookie`) and retries exactly once.

---

## 4. Data flow: REST for substance, SSE for liveness

The UI combines two channels:

- **REST (`lib/api-client.ts`)** — the full job payload: records, flagged rows, token usage,
  cost, duration, errors. Used on first load and re-fetched only when something material
  changes.
- **SSE (`GET /jobs/events`)** — a cheap, continuously streamed map of
  `job_id → { status, stage, progress }` for the signed-in user. Drives every live status pill, the
  dashboard counts, the "Processing…" stage hints, and the **live progress bar + step log** on the
  job detail page — without polling.

The backend emits a frame only when something changes, with periodic `: ping` heartbeats in
between, and re-applies the caller's identity (`identity_scope`) around every poll so the
stream stays RLS-scoped for its whole lifetime.

```mermaid
graph LR
    subgraph Browser
      RC["api-client.ts<br/>REST"]
      LS["live-jobs.tsx<br/>single EventSource"]
      UJ["useJobs()"]
      UI["StatsCards · JobsTable · JobDetail"]
    end
    API["FastAPI"]

    RC -->|GET /jobs/ , /jobs/:id| API
    LS -->|GET /jobs/events SSE| API
    LS -->|useLiveStatus / useLiveSnapshot| UI
    UJ -->|full list| UI
    LS -. "new job or terminal status" .-> UJ
    UJ -->|debounced re-fetch| RC
```

---

## 5. Live-update architecture (`lib/live-jobs.tsx`)

A single `EventSource` is opened once, high in the `(app)` layout via `<LiveJobsProvider>`, so
the stream persists across client-side navigations and is shared by every page.

**`LiveJobsStore`** is a tiny external store wrapping that connection:

- **Per-key isolation.** Each status pill subscribes to *only its own* `job_id` slice through
  `useSyncExternalStore`. When a frame arrives, slice object identity is preserved for any job
  whose `status`/`stage` is unchanged, so React bails out of re-rendering untouched rows — a
  status change updates just that one badge, never the whole table.
- **Connection state.** Exposes `connecting | open | reconnecting` for the header's live dot
  (`LiveIndicator`).
- **Resilience.** Refreshes the `billing.jwt` cookie before every (re)connect (the
  `EventSource` handshake carries only the cookie, no `Authorization` header), and reconnects
  with capped exponential backoff on error.

Public hooks:

| Hook | Re-renders when… | Used by |
| --- | --- | --- |
| `useLiveStatus(jobId)` | that one job's status/stage changes | `LiveStatusBadge`, `JobDetail` |
| `useLiveSnapshot()` | any job changes | `StatsCards`, `JobsTable`, `useJobs` |
| `useLiveConnection()` | the socket state changes | `LiveIndicator` |

```mermaid
sequenceDiagram
    participant ES as EventSource (/jobs/events)
    participant Store as LiveJobsStore
    participant Badge as LiveStatusBadge(job A)
    participant Stats as StatsCards

    ES-->>Store: data: { A:{processing,extracting}, B:{completed} }
    Store->>Store: diff → only A changed (stable ref for B)
    Store-->>Badge: notify key "A"
    Store-->>Stats: notify snapshot
    Note over Badge: re-renders (spinner + "Extracting records")
    Note over Stats: recomputes counts (live overlay)
```

### `useJobs()` (`lib/use-jobs.ts`)

Loads the full job list over REST, then watches `useLiveSnapshot()`. The lightweight SSE
payload can't carry records/metrics, so the hook triggers a **debounced** full re-fetch only
when it genuinely needs the heavy data: a brand-new `job_id` appears, or a job transitions to a
terminal state (`completed`/`failed`/`cancelled`) where records, cost, and errors first
materialise. Steady-state status churn (`pending → processing → stage updates`) costs zero
extra REST calls — it's painted straight from the SSE feed.

---

## 6. UI composition

- **`AppHeader`** — sticky, blurred header with brand, `NavLinks` (active-aware), the
  `LiveIndicator` dot, the signed-in email, and `SignOutButton`.
- **`StatsCards`** — five live-aware tiles (Total / Pending / Processing / Completed /
  Failed). Counts overlay the SSE snapshot onto the REST list, so they move in real time; the
  Processing icon spins while any job is active.
- **`JobsTable`** — the shared table (used full on `/jobs`, and trimmed to 5 recent rows on the
  dashboard). Status cells are `LiveStatusBadge`es bound to the SSE feed; supports status
  filtering and cancelling `pending` jobs. Columns: File · Status · Records · Flagged · Cost ·
  Duration · Created · Action.
- **`JobDetail`** — full metrics + records/flagged tables. While a job is active it renders
  `ProgressPanel` (a 0–100 bar + an accumulated step log of the agent's activity, fed by the
  `progress`/`stage` SSE slice) instead of the table, and auto-refetches the full job the moment
  the live status changes. The `RecordsTable` adds a **confidence** column (per-row badge; rows
  `< 70%` tinted red, "flag for review", else green), and a completed job offers **`ExportCsvButton`**
  — a client-side CSV download (Blob + `URL.createObjectURL`, with the confidence + review columns)
  that opens directly in Excel.
- **`UploadForm`** — file picker + "bypass cache" toggle; on success routes straight to
  `/jobs/:id` so the new job's progress can be watched live.
- **`stageLabel()` (`lib/format.ts`)** — maps the worker's raw `stage` values
  (`loading_pdf`, `extracting`, …) to human labels.

---

## 7. Loading, Suspense, error & not-found

The App Router's file conventions provide the boundaries; we supply tailored fallbacks.

| File | Role | Renders |
| --- | --- | --- |
| `app/(app)/**/loading.tsx` | **Suspense fallback** for each segment | Layout-matched skeletons (`StatsSkeleton`, `JobsTableSkeleton`) so the page doesn't flash empty |
| `app/loading.tsx` | Root Suspense fallback | Centered spinner |
| `app/error.tsx` | **Route error boundary** (client) | "Something went wrong" + `reset()`; logs `error.digest` |
| `app/global-error.tsx` | Root-layout error fallback | Self-contained `<html>/<body>` (the layout is gone, so it can't rely on it) |
| `app/not-found.tsx` | 404 | Friendly 404 with a link back to `/dashboard` |

Within `JobsTable`/`JobDetail` we also render empty states (no jobs yet) and inline error
alerts (`useJobs().error`) so a transient API hiccup degrades gracefully instead of throwing.

```mermaid
graph TD
    Nav[Navigate to segment] --> Susp{data ready?}
    Susp -->|no| Load[loading.tsx → skeleton]
    Susp -->|yes| Page[page renders]
    Page -->|throws| Err[error.tsx boundary → reset]
    Layout[(app)/layout throws] --> GErr[global-error.tsx]
    Unknown[Unknown URL] --> NF[not-found.tsx]
```

---

## 8. Key files

| Path | Responsibility |
| --- | --- |
| `lib/live-jobs.tsx` | Single-connection SSE store + `useLive*` hooks + `<LiveJobsProvider>` |
| `lib/use-jobs.ts` | REST job list kept fresh from the live feed |
| `lib/api-client.ts` | Browser REST client with 401 re-mint + retry |
| `lib/api.ts` | Server-only `getServerSession()` (auth gate) |
| `app/api/jwt-cookie/route.ts` | Mints the httpOnly `billing.jwt` for the API |
| `middleware.ts` | Edge auth guard for `/dashboard`, `/jobs`, `/upload` |
| `components/{app-header,nav-links,live-indicator}.tsx` | Shell + navigation + live dot |
| `components/{stats-cards,jobs-table,job-status-badge}.tsx` | Live stats, table, status pills |
| `components/jobs-skeletons.tsx` | Loading skeletons |

---

## 9. Running locally

```bash
cd frontend
pnpm install
pnpm dev          # http://localhost:3000  (expects the API at http://localhost:8000)
```

`API_BASE_URL` points the browser at the FastAPI backend (defaults to `http://localhost:8000`).
It is read on the server at request time and injected into the page as `window.__ENV__`, so it
resolves at runtime — no rebuild is needed to retarget the API. Sign in, upload a billing PDF,
and the job's status will advance
live — `pending → processing` (with stage hints) → `completed` — across the dashboard, the
jobs table, and the detail page, all from one shared SSE connection.

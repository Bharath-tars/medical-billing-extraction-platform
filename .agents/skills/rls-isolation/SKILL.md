---
name: rls-isolation
description: 'The auth + Row-Level Security + identity-propagation model for this repo — the primary grading axis. USE WHEN designing or changing authentication (Better Auth), DB roles, RLS policies, identity propagation into the DB session, connection pooling behavior, the worker''s DB identity, content-cache isolation, or the cross-user isolation test. Enforces: app connects as an RLS-subject role (never owner/BYPASSRLS), SET LOCAL + current_setting per transaction, owner-only USING/WITH CHECK policies on every user-owned table. Do NOT use for general DAO/route layering (use backend-architecture).'
---

# Auth, RLS & Identity Isolation

This is the heart of the assignment and the hardest-drilled debrief topic. Per-user
isolation must be **enforced by Postgres RLS**, not by application `WHERE` clauses.

## The isolation guarantee (the test that must pass)

> Signed in as user A, fetch user B's job by its exact ID — both through the API **and**
> directly against the DB as the role the app connects with. You must get **nothing**. A
> forgotten/wrong `WHERE` anywhere must not leak B's data. Another user's job is
> indistinguishable from one that does not exist.

If a missing app-layer filter could ever leak data, the bar is not met.

## Two database roles (never collapse them)

| Role | Used by | Properties |
|---|---|---|
| **Owner / migration role** (`POSTGRES_CONNECTION_STRING`, `billing`) | Alembic migrations only | owns schema; may bypass RLS. **Never** used by the running app. |
| **Application role** (`APP_DB_CONNECTION_STRING`, `billing_app`) | API **and** worker at runtime | **subject to RLS**; NOT the table owner; NOT `BYPASSRLS`/superuser; granted only DML it needs. |

Create the app role and `GRANT`s **in an Alembic migration**, and point the app/worker at
`APP_DB_CONNECTION_STRING`. Today the app reads `POSTGRES_CONNECTION_STRING`
([settings.py](../../../backend/app/config/settings.py)) — switch it to the app role as part
of the RLS work.

## RLS policy shape

Enable and force RLS on every user-owned table, then define owner-only policies:

```sql
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;          -- applies even to the table owner

CREATE POLICY jobs_isolation ON jobs
  USING      (user_id = current_setting('app.user_id', true)::uuid)   -- reads/updates/deletes
  WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);  -- inserts/updates
```

- Add a `user_id` ownership column to `jobs` (and any other user-owned table) via migration.
- `USING` filters rows the role can see; `WITH CHECK` stops writing rows you would not own.
- Default-deny: with no matching policy and no setting, queries return nothing.

## Propagating identity into the session

The policy reads `current_setting('app.user_id')`. Set it **per transaction** so it cannot
leak across pooled connections:

```sql
SET LOCAL app.user_id = '<authenticated-user-uuid>';
```

- `SET LOCAL` is **transaction-scoped** — it resets at COMMIT/ROLLBACK, so a returned pooled
  connection carries no stale identity. Plain `SET` (session-scoped) would leak under pooling
  — do not use it.
- Issue the `SET LOCAL` as the first statement inside the same transaction/session that runs
  the query (wrap it in the `ContextManager.session()` flow, e.g. a dependency that opens a
  transaction, sets the GUC from the authenticated user, then yields).
- Register the GUC (e.g. via `ALTER DATABASE … SET app.user_id = ''` or rely on the `true`
  "missing_ok" arg in `current_setting`) so an unset value is NULL, not an error → default-deny.

## Connection pooling caveat (state this in design.md)

A **session-scoped** setting on a transaction-pooled or reused connection outlives the request
and leaks to the next user. Using `SET LOCAL` inside an explicit transaction confines the
identity to that transaction, and the value is gone before the connection returns to the pool.
Be able to explain exactly why your design cannot leak here.

## How the API learns the caller

Better Auth issues/owns the session in the Next.js app, configured with **OpenID Connect**:
**1h access token**, **7d refresh token**, both in `httpOnly` `Secure` `SameSite` cookies
(never readable by client JS). The FastAPI API verifies the access token on each request,
extracts the user id (and tenant claim), and feeds it into the `SET LOCAL`. Identity is
**tenant-aware** (user = tenant for now) so moving to org-level isolation is a policy change,
not a re-plumb. Document the trust boundary and why you chose it over the alternatives in
[docs/design.md](../../../docs/design.md) §2.

## The worker's identity (M2 key sub-problem)

The worker has no HTTP request and no session. It must still write under the job owner's
identity. The worker is a **Postgres-polling loop** (no external broker); **Postgres is both
the source of truth and the job queue**.

1. The job row carries `user_id` (set at creation under the uploader's identity).
2. When the worker claims a job it opens a transaction, reads the claimed job's `user_id`, and
   `SET LOCAL app.user_id` to **that job's owner**, then reads the PDF + writes the result
   under RLS. The worker connects as the same RLS-subject app role.
3. The claim/recover paths that read pending or stalled rows before identity is set must be
   scoped deliberately so the worker never becomes a hole that bypasses isolation. Explain
   this in design.md §2.4.

## Concurrency-safe claiming

Two workers run. `claim_next_job` must guarantee no two workers grab the same row. Use a
single atomic statement:

```sql
UPDATE jobs SET status='processing', started_at=now()
WHERE id = (
  SELECT id FROM jobs WHERE status='pending'
  ORDER BY created_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
RETURNING *;
```

`FOR UPDATE SKIP LOCKED` is the safeguard — each worker locks and skips rows another worker
already holds; removing it lets two workers claim the same job. Crash recovery is a separate
sweep (`recover_stalled`) that resets jobs stuck in `processing` past a timeout back to
`pending`; a `processing` job never silently reverts otherwise. No Celery, Redis/Valkey, or
RabbitMQ — the DB alone meets the concurrency requirement.

## Cache isolation

Content-based caching must never cross the user boundary: a cache lookup is keyed by
(content fingerprint **+ owning user**), so a hit reuses only the same user's prior result.
RLS already scopes the lookup; keep the fingerprint query inside the user's identity. The
bypass flag forces a fresh job + full extraction. Document the fingerprint (e.g. SHA-256 of
PDF bytes), where it is stored, and failure modes in design.md §4.6.

## Debrief extensions (think ahead, don't build yet)

User → tenant isolation (org with many users); cross-tenant sharing of one document at the
RLS level without weakening default-deny; multi-worker/workflow across machines and how
identity travels to a detached worker. Sketch these in design.md §9.

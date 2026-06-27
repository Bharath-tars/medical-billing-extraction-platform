import type { ApiEnvelope, Job } from "./types";

declare global {
  interface Window {
    /** Runtime config injected by the server per request — see `lib/runtime-env.tsx`. */
    __ENV__?: { API_BASE_URL?: string };
  }
}

/**
 * Browser-side client for the FastAPI backend.
 *
 * The browser calls the API directly (no BFF), sending the httpOnly `billing.jwt` cookie via
 * `credentials: "include"`. The backend verifies that JWT against Better Auth's JWKS. When the
 * cookie is missing or expired the API responds 401; we then ask Better Auth for a fresh
 * session (which re-issues the JWT and re-sets the cookie through the server hook) and retry
 * the request once.
 */

/**
 * Resolve the API base URL at **runtime** — never inlined at build time.
 *
 * In the browser it comes from `window.__ENV__` (injected per request by the server); on the
 * server it is read straight from `process.env`. Using a plain (non-`NEXT_PUBLIC_`) variable
 * keeps the value out of the bundle, so one build can target different APIs by setting
 * `API_BASE_URL` at deploy time.
 */
export function apiBase(): string {
  if (typeof window !== "undefined") {
    return window.__ENV__?.API_BASE_URL || "http://localhost:8000";
  }
  return process.env.API_BASE_URL || "http://localhost:8000";
}

/** Ask the frontend to (re)issue the httpOnly `billing.jwt` cookie for the current session. */
export async function refreshJwtCookie(): Promise<void> {
  await fetch("/api/jwt-cookie", { credentials: "include", cache: "no-store" });
}

async function request(
  path: string,
  init?: RequestInit,
  allowRefresh = true,
): Promise<Response> {
  const res = await fetch(`${apiBase()}${path}`, {
    ...init,
    credentials: "include",
    cache: "no-store",
  });
  if (res.status === 401 && allowRefresh) {
    // Cookie missing/expired — re-mint it on the frontend origin, then retry exactly once.
    await refreshJwtCookie();
    return request(path, init, false);
  }
  return res;
}

async function unwrap<T>(res: Response): Promise<T | null> {
  if (!res.ok) return null;
  const body = (await res.json()) as ApiEnvelope<T>;
  return body.data;
}

export async function fetchJobs(status?: string): Promise<Job[]> {
  const qs = status && status !== "all" ? `?status=${encodeURIComponent(status)}` : "";
  return (await unwrap<Job[]>(await request(`/jobs/${qs}`))) ?? [];
}

export async function fetchJob(jobId: string): Promise<Job | null> {
  return unwrap<Job>(await request(`/jobs/${encodeURIComponent(jobId)}`));
}

export async function uploadJob(file: File, bypassCache: boolean): Promise<Job> {
  const body = new FormData();
  body.append("file", file);
  const res = await request(`/jobs/?bypass_cache=${bypassCache}`, {
    method: "POST",
    body,
  });
  if (!res.ok) {
    const msg = (await res.json().catch(() => ({}))) as { message?: string };
    throw new Error(msg?.message ?? `Upload failed (${res.status}).`);
  }
  const { data } = (await res.json()) as ApiEnvelope<Job>;
  if (!data) throw new Error("Upload returned no job.");
  return data;
}

export async function cancelJob(jobId: string): Promise<boolean> {
  const res = await request(`/jobs/${encodeURIComponent(jobId)}`, {
    method: "DELETE",
  });
  return res.ok;
}

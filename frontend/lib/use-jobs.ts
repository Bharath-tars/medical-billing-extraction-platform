"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { fetchJobs } from "@/lib/api-client";
import type { Job } from "@/lib/types";
import { useLiveSnapshot } from "@/lib/live-jobs";

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

export interface UseJobsResult {
  jobs: Job[];
  loading: boolean;
  error: boolean;
  refresh: () => Promise<void>;
}

/**
 * Loads the caller's full jobs over REST and keeps them fresh from the live SSE feed.
 *
 * Live status/stage is rendered per-row from {@link useLiveStatus}; this hook only pulls the
 * full list again when the cheap SSE payload can't tell the whole story — a brand-new job
 * appears, or a job reaches a terminal state (when records, metrics, and errors materialise).
 */
export function useJobs(): UseJobsResult {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const jobsRef = useRef<Job[]>([]);
  jobsRef.current = jobs;
  const debounce = useRef<ReturnType<typeof setTimeout> | null>(null);

  const live = useLiveSnapshot();

  const refresh = useCallback(async () => {
    try {
      const next = await fetchJobs();
      setJobs(next);
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    const byId = new Map(jobsRef.current.map((j) => [j.job_id, j.status]));
    let needFull = false;
    for (const [id, slice] of Object.entries(live)) {
      const prev = byId.get(id);
      if (prev === undefined || (prev !== slice.status && TERMINAL.has(slice.status))) {
        needFull = true;
        break;
      }
    }
    if (!needFull) return;
    if (debounce.current) clearTimeout(debounce.current);
    debounce.current = setTimeout(() => void refresh(), 400);
    return () => {
      if (debounce.current) clearTimeout(debounce.current);
    };
  }, [live, refresh]);

  return { jobs, loading, error, refresh };
}

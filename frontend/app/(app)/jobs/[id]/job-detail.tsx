"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, TriangleAlert } from "lucide-react";

import { fetchJob } from "@/lib/api-client";
import { useLiveStatus } from "@/lib/live-jobs";
import type { Job, JobStatus } from "@/lib/types";
import {
  formatDateTime,
  formatDuration,
  formatMoney,
  formatNumber,
} from "@/lib/format";
import { JobStatusBadge } from "@/components/job-status-badge";
import { RecordsTable } from "@/components/records-table";
import { FlaggedList } from "@/components/flagged-list";
import { ProgressPanel } from "@/components/progress-panel";
import { ExportCsvButton } from "@/components/export-csv-button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs uppercase tracking-wide text-muted-foreground">{label}</span>
      <span className="font-semibold tabular-nums">{value}</span>
    </div>
  );
}

function BackLink() {
  return (
    <Button variant="ghost" size="sm" asChild className="-ml-2 self-start">
      <Link href="/jobs">
        <ArrowLeft data-icon="inline-start" />
        Back to jobs
      </Link>
    </Button>
  );
}

const ACTIVE = new Set<JobStatus>(["pending", "processing"]);

/**
 * Live job detail. The full record/metrics payload comes from REST; the status/stage badge
 * tracks the shared SSE feed and re-fetches the full job when the live status changes (e.g.
 * processing → completed, when records and metrics first appear).
 */
export function JobDetail({ id }: { id: string }) {
  const [job, setJob] = useState<Job | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const live = useLiveStatus(id);

  const load = useCallback(async () => {
    try {
      const data = await fetchJob(id);
      setJob(data);
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  // Re-pull the full job whenever the live status diverges from what we have on screen.
  useEffect(() => {
    if (!live || !job) return;
    if (live.status !== job.status) load();
  }, [live, job, load]);

  if (loading) {
    return (
      <div className="flex flex-col gap-6">
        <BackLink />
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-32 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        <Alert variant="destructive">
          <TriangleAlert />
          <AlertTitle>Couldn&apos;t load this job</AlertTitle>
          <AlertDescription>
            The API is unreachable right now. Please try again in a moment.
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  if (!job) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        <Alert>
          <TriangleAlert />
          <AlertTitle>Job not found</AlertTitle>
          <AlertDescription>
            This job doesn&apos;t exist or isn&apos;t available to your account.
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  const status = live?.status ?? job.status;
  const stage = live?.stage ?? job.stage;
  const progress = live?.progress ?? job.progress;
  const isActive = ACTIVE.has(status);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <BackLink />
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold break-all">{job.pdf_filename}</h1>
          <JobStatusBadge status={status} stage={stage} />
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Job metrics</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-5 sm:grid-cols-3 lg:grid-cols-6">
          <Stat label="Records" value={formatNumber(job.records.length)} />
          <Stat label="Flagged" value={formatNumber(job.flagged.length)} />
          <Stat label="Cost" value={formatMoney(job.cost_usd)} />
          <Stat label="Tokens" value={formatNumber(job.token_usage?.total)} />
          <Stat label="Duration" value={formatDuration(job.processing_duration_seconds)} />
          <Stat label="Created" value={formatDateTime(job.created_at)} />
        </CardContent>
      </Card>

      {status === "failed" && (
        <Alert variant="destructive">
          <TriangleAlert />
          <AlertTitle>Extraction failed</AlertTitle>
          <AlertDescription>{job.error ?? "The worker reported an error."}</AlertDescription>
        </Alert>
      )}

      {job.flagged.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">Flagged for review</h2>
          <FlaggedList flagged={job.flagged} />
        </section>
      )}

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Extracted records</h2>
          {!isActive && job.records.length > 0 && (
            <ExportCsvButton records={job.records} filename={job.pdf_filename} />
          )}
        </div>
        {isActive ? (
          <ProgressPanel stage={stage} progress={progress} />
        ) : (
          <RecordsTable records={job.records} />
        )}
      </section>
    </div>
  );
}

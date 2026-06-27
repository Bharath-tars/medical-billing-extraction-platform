"use client";

import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { useLiveStatus } from "@/lib/live-jobs";
import { stageLabel } from "@/lib/format";
import type { JobStatus } from "@/lib/types";

const VARIANT: Record<JobStatus, React.ComponentProps<typeof Badge>["variant"]> = {
  completed: "default",
  processing: "secondary",
  pending: "outline",
  failed: "destructive",
  cancelled: "ghost",
};

/** Presentational status pill. Shows a spinner + stage hint while a job is processing. */
export function JobStatusBadge({
  status,
  stage,
}: {
  status: JobStatus;
  stage?: string | null;
}) {
  const label = status === "processing" ? stageLabel(stage) ?? "Processing" : status;
  return (
    <Badge variant={VARIANT[status]} className="capitalize">
      {status === "processing" && <Spinner data-icon="inline-start" />}
      {label}
    </Badge>
  );
}

/**
 * Live status pill bound to the SSE feed for a single job. Re-renders only when *this* job's
 * status/stage changes — the rest of the table stays put. Falls back to the last known REST
 * status/stage until the first live snapshot arrives.
 */
export function LiveStatusBadge({
  jobId,
  fallbackStatus,
  fallbackStage,
}: {
  jobId: string;
  fallbackStatus: JobStatus;
  fallbackStage?: string | null;
}) {
  const live = useLiveStatus(jobId);
  return (
    <JobStatusBadge
      status={live?.status ?? fallbackStatus}
      stage={live?.stage ?? fallbackStage}
    />
  );
}

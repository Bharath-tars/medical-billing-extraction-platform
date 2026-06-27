"use client";

import Link from "next/link";
import { ArrowRight, FileText, Flag, ShieldCheck } from "lucide-react";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { LiveStatusBadge } from "@/components/job-status-badge";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { Job } from "@/lib/types";

/** Compact list of the most recent jobs (links to detail). Not the full operational table. */
export function RecentActivity({ jobs, limit = 6 }: { jobs: Job[]; limit?: number }) {
  const recent = [...jobs]
    .sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""))
    .slice(0, limit);

  return (
    <Card className="lg:col-span-2">
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="text-base">Recent activity</CardTitle>
        <Link
          href="/jobs"
          className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
        >
          View all <ArrowRight className="size-3.5" />
        </Link>
      </CardHeader>
      <CardContent className="p-0">
        {recent.length === 0 ? (
          <p className="px-6 pb-6 text-sm text-muted-foreground">No documents yet.</p>
        ) : (
          <ul className="divide-y">
            {recent.map((j) => (
              <li key={j.job_id}>
                <Link
                  href={`/jobs/${j.job_id}`}
                  className="flex items-center gap-3 px-6 py-3 transition-colors hover:bg-muted/50"
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                    <FileText className="size-4" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium" title={j.pdf_filename}>
                      {j.pdf_filename}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {formatNumber(j.records?.length ?? 0)} records · {formatDateTime(j.created_at)}
                    </p>
                  </div>
                  <LiveStatusBadge
                    jobId={j.job_id}
                    fallbackStatus={j.status}
                    fallbackStage={j.stage}
                  />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

/** Surfaces jobs that produced flagged rows — the attorney's "needs a human" queue. */
export function FlaggedReview({ jobs }: { jobs: Job[] }) {
  const flagged = jobs
    .filter((j) => (j.flagged?.length ?? 0) > 0)
    .sort((a, b) => (b.flagged?.length ?? 0) - (a.flagged?.length ?? 0));
  const total = flagged.reduce((n, j) => n + (j.flagged?.length ?? 0), 0);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Flag className="size-4 text-amber-600 dark:text-amber-400" />
          Needs review
        </CardTitle>
        <CardDescription>
          {total > 0
            ? `${total} flagged ${total === 1 ? "record" : "records"} across ${flagged.length} ${flagged.length === 1 ? "document" : "documents"}`
            : "Uncertain extractions surface here"}
        </CardDescription>
      </CardHeader>
      <CardContent className="p-0">
        {flagged.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-6 pb-8 pt-2 text-center">
            <span className="flex size-10 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
              <ShieldCheck className="size-5" />
            </span>
            <p className="text-sm text-muted-foreground">
              Nothing needs review — every record was extracted with confidence.
            </p>
          </div>
        ) : (
          <ul className="divide-y">
            {flagged.slice(0, 5).map((j) => (
              <li key={j.job_id}>
                <Link
                  href={`/jobs/${j.job_id}`}
                  className="flex items-center gap-3 px-6 py-3 transition-colors hover:bg-muted/50"
                >
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400">
                    <Flag className="size-4" />
                  </span>
                  <p className="min-w-0 flex-1 truncate text-sm font-medium" title={j.pdf_filename}>
                    {j.pdf_filename}
                  </p>
                  <span className="shrink-0 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-400">
                    {j.flagged?.length} flagged
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

"use client";

import Link from "next/link";
import { Plus } from "lucide-react";

import { useJobs } from "@/lib/use-jobs";
import { StatsCards } from "@/components/stats-cards";
import { JobsTable } from "@/components/jobs-table";
import { StatsSkeleton, JobsTableSkeleton } from "@/components/jobs-skeletons";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

const RECENT_LIMIT = 5;

export function DashboardView() {
  const { jobs, loading, error, refresh } = useJobs();

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-muted-foreground">
            Live snapshot of your extraction jobs, updated as workers process them.
          </p>
        </div>
        <Button asChild>
          <Link href="/upload">
            <Plus data-icon="inline-start" />
            New upload
          </Link>
        </Button>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertTitle>Couldn&apos;t load your jobs</AlertTitle>
          <AlertDescription>
            The dashboard will keep retrying. Check that the API is reachable.
          </AlertDescription>
        </Alert>
      )}

      {loading ? <StatsSkeleton /> : <StatsCards jobs={jobs} />}

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Recent jobs</h2>
          <Button variant="link" asChild className="h-auto p-0">
            <Link href="/jobs">View all</Link>
          </Button>
        </div>
        {loading ? (
          <JobsTableSkeleton rows={RECENT_LIMIT} />
        ) : (
          <JobsTable
            jobs={jobs.slice(0, RECENT_LIMIT)}
            onChanged={refresh}
            showFilter={false}
          />
        )}
      </section>
    </div>
  );
}

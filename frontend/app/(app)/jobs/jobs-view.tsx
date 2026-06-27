"use client";

import Link from "next/link";
import { Plus } from "lucide-react";

import { useJobs } from "@/lib/use-jobs";
import { JobsTable } from "@/components/jobs-table";
import { JobsTableSkeleton } from "@/components/jobs-skeletons";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

export function JobsView() {
  const { jobs, loading, error, refresh } = useJobs();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Jobs</h1>
          <p className="text-sm text-muted-foreground">
            {loading
              ? "Loading your documents…"
              : `${jobs.length} ${jobs.length === 1 ? "document" : "documents"} — search, filter, and open any extraction. Statuses update live.`}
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
            The list will keep retrying. Check that the API is reachable.
          </AlertDescription>
        </Alert>
      )}

      {loading ? (
        <JobsTableSkeleton rows={8} />
      ) : (
        <JobsTable jobs={jobs} onChanged={refresh} showFilter showSearch />
      )}
    </div>
  );
}

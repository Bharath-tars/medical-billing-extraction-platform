"use client";

import Link from "next/link";
import { Plus } from "lucide-react";

import { useJobs } from "@/lib/use-jobs";
import { KpiCards } from "@/components/kpi-cards";
import { JobsOverTimeChart, StatusDonut } from "@/components/dashboard-charts";
import { RecentActivity, FlaggedReview } from "@/components/dashboard-activity";
import { StatsSkeleton } from "@/components/jobs-skeletons";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

export function DashboardView() {
  const { jobs, loading, error } = useJobs();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="text-sm text-muted-foreground">
            Extraction analytics across your documents — updated live as workers finish.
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
          <AlertTitle>Couldn&apos;t load your analytics</AlertTitle>
          <AlertDescription>
            The dashboard will keep retrying. Check that the API is reachable.
          </AlertDescription>
        </Alert>
      )}

      {loading ? (
        <StatsSkeleton />
      ) : (
        <KpiCards jobs={jobs} />
      )}

      {loading ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Skeleton className="h-[320px] lg:col-span-2" />
          <Skeleton className="h-[320px]" />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <JobsOverTimeChart jobs={jobs} />
            <StatusDonut jobs={jobs} />
          </div>
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <RecentActivity jobs={jobs} />
            <FlaggedReview jobs={jobs} />
          </div>
        </>
      )}
    </div>
  );
}

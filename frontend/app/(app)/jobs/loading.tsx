import { Skeleton } from "@/components/ui/skeleton";
import { StatsSkeleton, JobsTableSkeleton } from "@/components/jobs-skeletons";

export default function Loading() {
  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2">
          <Skeleton className="h-7 w-24" />
          <Skeleton className="h-4 w-80" />
        </div>
        <Skeleton className="h-9 w-32" />
      </div>
      <StatsSkeleton />
      <JobsTableSkeleton rows={6} />
    </div>
  );
}

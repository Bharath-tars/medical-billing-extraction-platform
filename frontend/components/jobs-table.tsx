"use client";

import { useCallback, useMemo, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { ArrowUpRight, Search } from "lucide-react";

import { cancelJob } from "@/lib/api-client";
import { useLiveSnapshot } from "@/lib/live-jobs";
import type { Job, JobStatus } from "@/lib/types";
import { formatDateTime, formatDuration, formatMoney } from "@/lib/format";
import { LiveStatusBadge } from "@/components/job-status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty";

const FILTERS: { label: string; value: string }[] = [
  { label: "All", value: "all" },
  { label: "Pending", value: "pending" },
  { label: "Processing", value: "processing" },
  { label: "Completed", value: "completed" },
  { label: "Failed", value: "failed" },
];

export interface JobsTableProps {
  jobs: Job[];
  onChanged?: () => void;
  showFilter?: boolean;
  showSearch?: boolean;
}

/** Shared jobs table. Status pills bind to the live SSE feed; cancel acts on pending jobs. */
export function JobsTable({
  jobs,
  onChanged,
  showFilter = true,
  showSearch = false,
}: JobsTableProps) {
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const live = useLiveSnapshot();

  const effectiveStatus = (job: Job): JobStatus => live[job.job_id]?.status ?? job.status;

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return jobs.filter((j) => {
      const statusOk = filter === "all" || (live[j.job_id]?.status ?? j.status) === filter;
      const searchOk = !q || j.pdf_filename.toLowerCase().includes(q);
      return statusOk && searchOk;
    });
  }, [jobs, live, filter, query]);

  const cancel = useCallback(
    async (jobId: string) => {
      if (await cancelJob(jobId)) {
        toast.success("Job cancelled.");
        onChanged?.();
      } else {
        toast.error("Could not cancel job.");
      }
    },
    [onChanged],
  );

  return (
    <div className="flex flex-col gap-4">
      {(showFilter || showSearch) && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          {showFilter ? (
            <ToggleGroup
              type="single"
              value={filter}
              onValueChange={(v) => v && setFilter(v)}
              variant="outline"
              size="sm"
              className="w-fit"
            >
              {FILTERS.map((f) => (
                <ToggleGroupItem key={f.value} value={f.value}>
                  {f.label}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
          ) : (
            <span />
          )}
          {showSearch && (
            <div className="relative w-full sm:w-64">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search by filename…"
                className="pl-8"
                aria-label="Search jobs by filename"
              />
            </div>
          )}
        </div>
      )}

      {visible.length === 0 ? (
        <Empty className="rounded-lg border border-dashed">
          <EmptyHeader>
            <EmptyTitle>No jobs to show</EmptyTitle>
            <EmptyDescription>
              {filter === "all"
                ? "Upload a billing PDF to start your first extraction."
                : `No ${filter} jobs right now.`}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>File</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Records</TableHead>
                <TableHead className="text-right">Flagged</TableHead>
                <TableHead className="text-right">Cost</TableHead>
                <TableHead className="text-right">Duration</TableHead>
                <TableHead className="whitespace-nowrap">Created</TableHead>
                <TableHead className="text-right">Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((job) => {
                const status = effectiveStatus(job);
                return (
                  <TableRow key={job.job_id}>
                    <TableCell className="max-w-[220px] truncate font-medium">
                      <Link
                        href={`/jobs/${job.job_id}`}
                        className="hover:underline"
                        title={job.pdf_filename}
                      >
                        {job.pdf_filename}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <LiveStatusBadge
                        jobId={job.job_id}
                        fallbackStatus={job.status}
                        fallbackStage={job.stage}
                      />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {job.records.length || "—"}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {job.flagged.length || "—"}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {formatMoney(job.cost_usd)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {formatDuration(job.processing_duration_seconds)}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-muted-foreground">
                      {formatDateTime(job.created_at)}
                    </TableCell>
                    <TableCell className="text-right">
                      {status === "pending" ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => cancel(job.job_id)}
                        >
                          Cancel
                        </Button>
                      ) : (
                        <Button variant="ghost" size="sm" asChild>
                          <Link href={`/jobs/${job.job_id}`}>
                            View
                            <ArrowUpRight data-icon="inline-end" />
                          </Link>
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

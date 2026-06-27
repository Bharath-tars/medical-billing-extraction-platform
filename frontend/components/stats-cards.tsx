"use client";

import { useMemo } from "react";
import {
  CheckCircle2,
  Clock,
  Layers,
  Loader2,
  XCircle,
  type LucideIcon,
} from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { useLiveSnapshot } from "@/lib/live-jobs";
import type { Job, JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

type Tone = "default" | "amber" | "blue" | "emerald" | "rose";

const CARDS: {
  key: "total" | JobStatus;
  label: string;
  icon: LucideIcon;
  tone: Tone;
  spin?: boolean;
}[] = [
  { key: "total", label: "Total jobs", icon: Layers, tone: "default" },
  { key: "pending", label: "Pending", icon: Clock, tone: "amber" },
  { key: "processing", label: "Processing", icon: Loader2, tone: "blue", spin: true },
  { key: "completed", label: "Completed", icon: CheckCircle2, tone: "emerald" },
  { key: "failed", label: "Failed", icon: XCircle, tone: "rose" },
];

const TONE_ICON: Record<Tone, string> = {
  default: "bg-muted text-foreground",
  amber: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  blue: "bg-blue-500/10 text-blue-600 dark:text-blue-400",
  emerald: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  rose: "bg-rose-500/10 text-rose-600 dark:text-rose-400",
};

/** Live aggregate counts. Overlays the SSE status feed onto the REST job list. */
export function StatsCards({ jobs }: { jobs: Job[] }) {
  const live = useLiveSnapshot();

  const counts = useMemo(() => {
    const c = { total: jobs.length, pending: 0, processing: 0, completed: 0, failed: 0 };
    for (const job of jobs) {
      const status = live[job.job_id]?.status ?? job.status;
      if (status === "pending") c.pending += 1;
      else if (status === "processing") c.processing += 1;
      else if (status === "completed") c.completed += 1;
      else if (status === "failed") c.failed += 1;
    }
    return c;
  }, [jobs, live]);

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {CARDS.map(({ key, label, icon: Icon, tone, spin }) => {
        const value = counts[key as keyof typeof counts];
        const active = spin && value > 0;
        return (
          <Card key={key}>
            <CardContent className="flex items-center gap-3 p-4">
              <span
                className={cn(
                  "flex size-9 shrink-0 items-center justify-center rounded-lg",
                  TONE_ICON[tone],
                )}
              >
                <Icon className={cn("size-4.5", active && "animate-spin")} />
              </span>
              <div className="min-w-0">
                <p className="text-2xl font-semibold tabular-nums leading-none">{value}</p>
                <p className="mt-1 truncate text-xs text-muted-foreground">{label}</p>
              </div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

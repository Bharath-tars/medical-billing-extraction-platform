"use client";

import { useMemo } from "react";
import {
  CheckCircle2,
  DollarSign,
  FileText,
  ListChecks,
  type LucideIcon,
} from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { useLiveSnapshot } from "@/lib/live-jobs";
import { formatDuration, formatMoney, formatNumber } from "@/lib/format";
import type { Job } from "@/lib/types";
import { cn } from "@/lib/utils";

type Tone = "indigo" | "emerald" | "amber" | "sky";

const TONE: Record<Tone, string> = {
  indigo: "bg-primary/10 text-primary",
  emerald: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  amber: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  sky: "bg-sky-500/10 text-sky-600 dark:text-sky-400",
};

function Kpi({
  icon: Icon,
  tone,
  label,
  value,
  sub,
}: {
  icon: LucideIcon;
  tone: Tone;
  label: string;
  value: string;
  sub?: string;
}) {
  return (
    <Card>
      <CardContent className="flex items-start gap-4 p-5">
        <span
          className={cn(
            "flex size-11 shrink-0 items-center justify-center rounded-xl",
            TONE[tone],
          )}
        >
          <Icon className="size-5.5" />
        </span>
        <div className="min-w-0">
          <p className="text-3xl font-semibold leading-none tracking-tight tabular-nums">
            {value}
          </p>
          <p className="mt-1.5 text-sm font-medium">{label}</p>
          {sub && <p className="mt-0.5 truncate text-xs text-muted-foreground">{sub}</p>}
        </div>
      </CardContent>
    </Card>
  );
}

/** Headline analytics for the dashboard, aggregated from the caller's jobs (live-aware). */
export function KpiCards({ jobs }: { jobs: Job[] }) {
  const live = useLiveSnapshot();

  const m = useMemo(() => {
    let records = 0,
      flagged = 0,
      spend = 0,
      tokens = 0,
      durSum = 0,
      durN = 0,
      completed = 0,
      failed = 0;
    for (const j of jobs) {
      const status = live[j.job_id]?.status ?? j.status;
      records += j.records?.length ?? 0;
      flagged += j.flagged?.length ?? 0;
      spend += j.cost_usd ?? 0;
      tokens += j.token_usage?.total ?? 0;
      if (j.processing_duration_seconds != null) {
        durSum += j.processing_duration_seconds;
        durN += 1;
      }
      if (status === "completed") completed += 1;
      else if (status === "failed") failed += 1;
    }
    const rate =
      completed + failed > 0 ? Math.round((completed / (completed + failed)) * 100) : null;
    return {
      docs: jobs.length,
      records,
      flagged,
      spend,
      tokens,
      avg: durN ? durSum / durN : null,
      rate,
      completed,
      failed,
    };
  }, [jobs, live]);

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Kpi
        icon={FileText}
        tone="indigo"
        label="Documents processed"
        value={formatNumber(m.docs)}
        sub={`${m.completed} completed · ${m.failed} failed`}
      />
      <Kpi
        icon={ListChecks}
        tone="emerald"
        label="Records extracted"
        value={formatNumber(m.records)}
        sub={`${m.flagged} flagged for review`}
      />
      <Kpi
        icon={DollarSign}
        tone="amber"
        label="Total spend"
        value={formatMoney(m.spend)}
        sub={`${formatNumber(m.tokens)} tokens used`}
      />
      <Kpi
        icon={CheckCircle2}
        tone="sky"
        label="Success rate"
        value={m.rate != null ? `${m.rate}%` : "—"}
        sub={m.avg != null ? `avg ${formatDuration(m.avg)} per document` : undefined}
      />
    </div>
  );
}

"use client";

import { useMemo } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useLiveSnapshot } from "@/lib/live-jobs";
import type { Job, JobStatus } from "@/lib/types";

const TOOLTIP_STYLE = {
  background: "var(--popover)",
  border: "1px solid var(--border)",
  borderRadius: "0.5rem",
  fontSize: "12px",
  color: "var(--popover-foreground)",
  boxShadow: "0 4px 16px -4px rgb(0 0 0 / 0.15)",
} as const;

// ---------------------------------------------------------------- jobs over time

function buildDailySeries(jobs: Job[], days: number) {
  const buckets = new Map<string, number>();
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(today);
    d.setDate(d.getDate() - i);
    buckets.set(d.toISOString().slice(0, 10), 0);
  }
  for (const j of jobs) {
    if (!j.created_at) continue;
    const key = new Date(j.created_at).toISOString().slice(0, 10);
    if (buckets.has(key)) buckets.set(key, (buckets.get(key) ?? 0) + 1);
  }
  return [...buckets.entries()].map(([date, count]) => ({
    date,
    count,
    label: new Date(date).toLocaleDateString("en-US", { month: "short", day: "numeric" }),
  }));
}

export function JobsOverTimeChart({ jobs }: { jobs: Job[] }) {
  const data = useMemo(() => buildDailySeries(jobs, 14), [jobs]);
  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle className="text-base">Documents over time</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="h-[240px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ left: -18, right: 8, top: 4, bottom: 0 }}>
              <defs>
                <linearGradient id="fillJobs" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={false}
                fontSize={11}
                stroke="var(--muted-foreground)"
                interval="preserveStartEnd"
                minTickGap={24}
              />
              <YAxis
                allowDecimals={false}
                tickLine={false}
                axisLine={false}
                fontSize={11}
                width={28}
                stroke="var(--muted-foreground)"
              />
              <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ stroke: "var(--border)" }} />
              <Area
                type="monotone"
                dataKey="count"
                name="Documents"
                stroke="var(--chart-1)"
                strokeWidth={2}
                fill="url(#fillJobs)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}

// ---------------------------------------------------------------- status donut

const STATUS_META: { key: JobStatus; label: string; color: string }[] = [
  { key: "completed", label: "Completed", color: "var(--chart-3)" },
  { key: "processing", label: "Processing", color: "var(--chart-2)" },
  { key: "pending", label: "Pending", color: "var(--chart-4)" },
  { key: "failed", label: "Failed", color: "var(--chart-5)" },
  { key: "cancelled", label: "Cancelled", color: "var(--muted-foreground)" },
];

export function StatusDonut({ jobs }: { jobs: Job[] }) {
  const live = useLiveSnapshot();
  const { data, total } = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const j of jobs) {
      const s = live[j.job_id]?.status ?? j.status;
      counts[s] = (counts[s] ?? 0) + 1;
    }
    const data = STATUS_META.map((m) => ({ ...m, value: counts[m.key] ?? 0 })).filter(
      (d) => d.value > 0,
    );
    return { data, total: jobs.length };
  }, [jobs, live]);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Status breakdown</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="relative h-[200px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                dataKey="value"
                nameKey="label"
                innerRadius={58}
                outerRadius={84}
                paddingAngle={data.length > 1 ? 2 : 0}
                strokeWidth={0}
              >
                {data.map((d) => (
                  <Cell key={d.key} fill={d.color} />
                ))}
              </Pie>
              <Tooltip contentStyle={TOOLTIP_STYLE} />
            </PieChart>
          </ResponsiveContainer>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-3xl font-semibold tabular-nums">{total}</span>
            <span className="text-xs text-muted-foreground">documents</span>
          </div>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5">
          {data.map((d) => (
            <div key={d.key} className="flex items-center gap-2 text-xs">
              <span
                className="size-2.5 shrink-0 rounded-[3px]"
                style={{ background: d.color }}
              />
              <span className="text-muted-foreground">{d.label}</span>
              <span className="ml-auto font-medium tabular-nums">{d.value}</span>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

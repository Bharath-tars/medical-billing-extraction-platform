"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Loader2 } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { stageLabel } from "@/lib/format";

/**
 * Live extraction progress while a job runs: a 0–100 bar, the current activity, and a
 * step-by-step log it accumulates from the stage messages streamed over SSE — so the user sees
 * exactly what the agent is doing (loading, reading pages, extracting, saving) in real time.
 */
export function ProgressPanel({
  stage,
  progress,
}: {
  stage: string | null | undefined;
  progress: number | null | undefined;
}) {
  const pct = Math.max(0, Math.min(100, progress ?? 0));
  const [log, setLog] = useState<string[]>([]);
  const lastRef = useRef<string | null>(null);

  useEffect(() => {
    const label = stageLabel(stage);
    if (label && label !== lastRef.current) {
      lastRef.current = label;
      setLog((prev) => (prev[prev.length - 1] === label ? prev : [...prev, label]));
    }
  }, [stage]);

  return (
    <Card className="border-primary/30 bg-primary/[0.03]">
      <CardContent className="flex flex-col gap-4 p-5">
        <div className="flex items-center gap-2 text-sm font-medium">
          <Loader2 className="size-4 animate-spin text-primary" />
          Extraction in progress
          <span className="ml-auto tabular-nums text-muted-foreground">{pct}%</span>
        </div>

        <div
          className="h-2 w-full overflow-hidden rounded-full bg-muted"
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className="h-full rounded-full bg-primary transition-all duration-500 ease-out"
            style={{ width: `${pct}%` }}
          />
        </div>

        {log.length > 0 ? (
          <ol className="flex flex-col gap-2 border-t pt-3 text-xs">
            {log.map((step, i) => {
              const active = i === log.length - 1;
              return (
                <li key={`${i}-${step}`} className="flex items-center gap-2">
                  {active ? (
                    <Loader2 className="size-3.5 shrink-0 animate-spin text-primary" />
                  ) : (
                    <Check className="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                  )}
                  <span className={active ? "font-medium text-foreground" : "text-muted-foreground"}>
                    {step}
                  </span>
                </li>
              );
            })}
          </ol>
        ) : (
          <p className="text-xs text-muted-foreground">
            This page updates automatically as the worker processes your document.
          </p>
        )}
      </CardContent>
    </Card>
  );
}

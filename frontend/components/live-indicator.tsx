"use client";

import { useLiveConnection } from "@/lib/live-jobs";
import { cn } from "@/lib/utils";

const LABELS = {
  open: "Live",
  connecting: "Connecting…",
  reconnecting: "Reconnecting…",
} as const;

/** Small dot + label reflecting the shared SSE connection state. */
export function LiveIndicator({ className }: { className?: string }) {
  const state = useLiveConnection();
  const online = state === "open";

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground",
        className,
      )}
      title={`Live updates: ${LABELS[state]}`}
    >
      <span className="relative flex size-2">
        {online && (
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-500/70" />
        )}
        <span
          className={cn(
            "relative inline-flex size-2 rounded-full",
            online ? "bg-emerald-500" : "bg-amber-500",
          )}
        />
      </span>
      {LABELS[state]}
    </span>
  );
}

import { cn } from "@/lib/utils";

/**
 * Per-record extraction confidence (0–1) shown as a color-coded percentage.
 * Below 0.70 → red ("flag for review"); 0.70+ → green; unknown → an em dash.
 */
export function ConfidenceBadge({
  confidence,
}: {
  confidence: number | null | undefined;
}) {
  if (confidence === null || confidence === undefined) {
    return <span className="text-muted-foreground">—</span>;
  }
  const pct = Math.round(confidence * 100);
  const low = confidence < 0.7;
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium tabular-nums",
        low
          ? "bg-red-100 text-red-700 dark:bg-red-950/50 dark:text-red-300"
          : "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300",
      )}
      title={low ? "Below 70% — flag for review" : "High confidence"}
    >
      {pct}%
    </span>
  );
}

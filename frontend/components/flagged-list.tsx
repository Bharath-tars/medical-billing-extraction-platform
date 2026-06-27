import { TriangleAlert } from "lucide-react";

import type { FlaggedRecord } from "@/lib/types";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";

function severityVariant(
  severity: string | null | undefined,
): React.ComponentProps<typeof Badge>["variant"] {
  if (severity === "high") return "destructive";
  if (severity === "medium") return "secondary";
  return "outline";
}

export function FlaggedList({ flagged }: { flagged: FlaggedRecord[] }) {
  if (flagged.length === 0) return null;

  return (
    <div className="flex flex-col gap-3">
      {flagged.map((f, i) => (
        <Alert key={i} variant={f.severity === "high" ? "destructive" : "default"}>
          <TriangleAlert />
          <AlertTitle className="flex items-center gap-2">
            {f.fields.length > 0 ? f.fields.join(", ") : "Document-wide"}
            <Badge variant={severityVariant(f.severity)} className="capitalize">
              {f.severity ?? "review"}
            </Badge>
            {f.row != null && (
              <span className="text-xs text-muted-foreground">row {f.row}</span>
            )}
            {f.page && (
              <span className="text-xs text-muted-foreground">page {f.page}</span>
            )}
          </AlertTitle>
          <AlertDescription>{f.reason}</AlertDescription>
        </Alert>
      ))}
    </div>
  );
}

import { ShieldCheck } from "lucide-react";

/** Static site-wide footer. */
export function AppFooter() {
  return (
    <footer className="border-t py-4 text-center text-xs text-muted-foreground">
      <p className="inline-flex items-center justify-center gap-1.5">
        <ShieldCheck className="size-3.5 text-primary" aria-hidden />
        Billing Extraction Platform — per-user isolation enforced by PostgreSQL Row-Level Security
      </p>
    </footer>
  );
}

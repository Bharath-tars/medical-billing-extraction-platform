import type { BillingRecord } from "@/lib/types";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ConfidenceBadge } from "@/components/confidence-badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Empty, EmptyHeader, EmptyTitle } from "@/components/ui/empty";

function dash(value: string | null | undefined) {
  return value && value.length > 0 ? value : "—";
}

export function RecordsTable({ records }: { records: BillingRecord[] }) {
  if (records.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>No billing records extracted</EmptyTitle>
        </EmptyHeader>
      </Empty>
    );
  }

  return (
    <div className="rounded-lg border [&>[data-slot=table-container]]:max-h-[32rem] [&>[data-slot=table-container]]:overflow-auto">
      <Table>
        <TableHeader className="sticky top-0 z-10 bg-background [&_tr]:border-b-0 [&_th]:border-b [&_th]:shadow-[inset_0_-1px_0_var(--border)]">
          <TableRow>
            <TableHead>Treatment date</TableHead>
            <TableHead>Provider</TableHead>
            <TableHead>CPT</TableHead>
            <TableHead className="text-right">Charges</TableHead>
            <TableHead className="text-right">Ins. paid</TableHead>
            <TableHead className="text-right">Adjustment</TableHead>
            <TableHead className="text-right">Payments</TableHead>
            <TableHead className="text-right">Balance</TableHead>
            <TableHead>Page</TableHead>
            <TableHead className="text-right">Confidence</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {records.map((r, i) => (
            <TableRow
              key={i}
              className={cn(
                r.confidence != null &&
                  (r.confidence < 0.7
                    ? "bg-red-500/[0.06] hover:bg-red-500/10"
                    : "bg-emerald-500/[0.04] hover:bg-emerald-500/[0.08]"),
              )}
              title={
                r.confidence != null && r.confidence < 0.7
                  ? "Low confidence — flag for review"
                  : undefined
              }
            >
              <TableCell className="whitespace-nowrap">{dash(r.treatment_date)}</TableCell>
              <TableCell className="max-w-[180px] truncate">{dash(r.provider)}</TableCell>
              <TableCell className="font-mono text-xs">
                {r.cpt_codes && r.cpt_codes.length > 0 ? r.cpt_codes.join(", ") : "—"}
              </TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(r.total_charges)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(r.ins_paid)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(r.adjustment)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(r.payments)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(r.balance)}</TableCell>
              <TableCell className="text-muted-foreground">{dash(r.page)}</TableCell>
              <TableCell className="text-right">
                <ConfidenceBadge confidence={r.confidence} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

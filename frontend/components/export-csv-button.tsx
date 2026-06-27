"use client";

import { Download } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { BillingRecord } from "@/lib/types";

const HEADERS = [
  "Treatment Date",
  "Provider",
  "CPT Codes",
  "Insurers",
  "Third Parties",
  "Total Charges",
  "Insurance Paid",
  "Adjustment",
  "Payments",
  "Balance",
  "Page",
  "Confidence %",
  "Review",
];

function esc(value: unknown): string {
  if (value === null || value === undefined) return "";
  const s = String(value);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Download the extracted records as a CSV (opens directly in Excel). Client-side, no backend. */
export function ExportCsvButton({
  records,
  filename,
}: {
  records: BillingRecord[];
  filename: string;
}) {
  function onExport() {
    if (records.length === 0) return;
    const rows = records.map((r) => [
      r.treatment_date,
      r.provider,
      (r.cpt_codes ?? []).join("; "),
      (r.insurers ?? []).join("; "),
      (r.third_parties ?? []).join("; "),
      r.total_charges,
      r.ins_paid,
      r.adjustment,
      r.payments,
      r.balance,
      r.page,
      r.confidence != null ? Math.round(r.confidence * 100) : "",
      r.confidence != null && r.confidence < 0.7 ? "flag for review" : "",
    ]);
    // BOM + CRLF so Excel opens it cleanly as UTF-8.
    const csv =
      "﻿" + [HEADERS, ...rows].map((row) => row.map(esc).join(",")).join("\r\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${filename.replace(/\.pdf$/i, "")}-records.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <Button
      variant="outline"
      size="sm"
      onClick={onExport}
      disabled={records.length === 0}
    >
      <Download data-icon="inline-start" />
      Export CSV
    </Button>
  );
}

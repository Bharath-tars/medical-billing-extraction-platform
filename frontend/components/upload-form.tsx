"use client";

import { useRef, useState } from "react";
import { toast } from "sonner";
import { Upload } from "lucide-react";

import { uploadJob } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Spinner } from "@/components/ui/spinner";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";

export function UploadForm({ onUploaded }: { onUploaded?: (jobId: string) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [bypassCache, setBypassCache] = useState(false);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      toast.error("Choose a PDF to upload.");
      return;
    }
    setBusy(true);
    try {
      const job = await uploadJob(file, bypassCache);
      toast.success(
        job.status === "completed"
          ? "Matched a cached result — job ready."
          : "Upload accepted — extraction queued.",
      );
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
      onUploaded?.(job.job_id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4">
      <Field>
        <FieldLabel htmlFor="pdf">Billing PDF</FieldLabel>
        <Input
          id="pdf"
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
        <FieldDescription>
          Only PDFs. The file is processed asynchronously and scoped to your account.
        </FieldDescription>
      </Field>

      <Field orientation="horizontal">
        <Checkbox
          id="bypass"
          checked={bypassCache}
          onCheckedChange={(v) => setBypassCache(v === true)}
        />
        <FieldLabel htmlFor="bypass" className="font-normal">
          Bypass cache and force a fresh extraction
        </FieldLabel>
      </Field>

      <Button type="submit" disabled={busy} className="self-start">
        {busy ? (
          <Spinner data-icon="inline-start" />
        ) : (
          <Upload data-icon="inline-start" />
        )}
        Upload &amp; extract
      </Button>
    </form>
  );
}

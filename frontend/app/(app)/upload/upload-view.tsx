"use client";

import { useRouter } from "next/navigation";
import { FileUp, Info } from "lucide-react";

import { UploadForm } from "@/components/upload-form";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export function UploadView() {
  const router = useRouter();

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Upload a document</h1>
        <p className="text-sm text-muted-foreground">
          Drop in a medical billing PDF to extract structured records.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileUp className="size-5 text-primary" />
            Billing document
          </CardTitle>
          <CardDescription>
            We fingerprint each file, so re-uploading an identical PDF reuses your cached
            result unless you force a fresh extraction.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {/* On success, jump straight to the new job so its progress can be watched live. */}
          <UploadForm onUploaded={(jobId) => router.push(`/jobs/${jobId}`)} />
        </CardContent>
      </Card>

      <div className="flex items-start gap-2 rounded-lg border border-dashed bg-muted/30 p-4 text-sm text-muted-foreground">
        <Info className="mt-0.5 size-4 shrink-0" />
        <p>
          Processing happens asynchronously on a worker. You&apos;ll be taken to the job page,
          where the status advances live through reading, extraction, and completion.
        </p>
      </div>
    </div>
  );
}

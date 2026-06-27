import type { Metadata } from "next";

import "./globals.css";
import { Geist } from "next/font/google";
import { cn } from "@/lib/utils";
import { Toaster } from "@/components/ui/sonner";
import { AppFooter } from "@/components/app-footer";

const geist = Geist({ subsets: ["latin"], variable: "--font-sans" });

export const metadata: Metadata = {
  metadataBase: new URL(process.env.BETTER_AUTH_URL ?? "http://localhost:3000"),
  title: {
    default: "Medical Billing Extraction",
    template: "%s · Built By Bharath",
  },
  description:
    "Upload medical billing PDFs and turn them into structured, reviewable billing records with AI-powered extraction.",
  applicationName: "Medical Billing Extraction",
  authors: [{ name: "Bharath" }],
  creator: "Bharath",
  publisher: "Bharath",
  keywords: [
    "medical billing",
    "billing extraction",
    "PDF extraction",
    "healthcare",
    "document AI",
    "structured data",
  ],
  // Auth-gated tool that handles billing/PHI data — keep it out of search indexes.
  robots: { index: false, follow: false },
  openGraph: {
    type: "website",
    siteName: "Medical Billing Extraction",
    title: "Medical Billing Extraction · Built By Bharath",
    description:
      "Upload medical billing PDFs and turn them into structured, reviewable billing records.",
  },
  twitter: {
    card: "summary",
    creator: "Bharath",
    title: "Medical Billing Extraction · Built By Bharath",
    description:
      "Upload medical billing PDFs and turn them into structured, reviewable billing records.",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={cn("font-sans", geist.variable)}>
      <body
        className="flex min-h-screen flex-col bg-background text-foreground antialiased"
        suppressHydrationWarning
      >
        {children}
        <AppFooter />
        <Toaster richColors position="top-center" />
      </body>
    </html>
  );
}

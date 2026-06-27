import Link from "next/link";
import { FileText } from "lucide-react";

import { SignOutButton } from "@/components/sign-out-button";
import { NavLinks } from "@/components/nav-links";
import { LiveIndicator } from "@/components/live-indicator";

export function AppHeader({ email }: { email?: string | null }) {
  return (
    <header className="sticky top-0 z-20 border-b bg-background/80 backdrop-blur supports-[backdrop-filter]:bg-background/60">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4 sm:px-6">
        <Link
          href="/dashboard"
          className="flex shrink-0 items-center gap-2 font-semibold"
        >
          <FileText className="size-5 text-primary" />
          <span className="hidden md:inline">Billing Extraction</span>
        </Link>

        <NavLinks />

        <div className="ml-auto flex items-center gap-3">
          <LiveIndicator className="hidden sm:inline-flex" />
          {email && (
            <span className="hidden text-sm text-muted-foreground lg:inline">{email}</span>
          )}
          <SignOutButton />
        </div>
      </div>
    </header>
  );
}

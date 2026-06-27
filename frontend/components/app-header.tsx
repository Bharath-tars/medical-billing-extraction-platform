import Link from "next/link";
import { FileText } from "lucide-react";

import { SignOutButton } from "@/components/sign-out-button";
import { NavLinks } from "@/components/nav-links";
import { LiveIndicator } from "@/components/live-indicator";
import { ThemeToggle } from "@/components/theme-toggle";

/**
 * Mobile top bar. On desktop the {@link AppSidebar} owns navigation, so the layout hides this
 * (`md:hidden`); here it carries the brand, nav, live status, theme toggle, and sign-out.
 */
export function AppHeader({ email }: { email?: string | null }) {
  return (
    <header className="sticky top-0 z-20 border-b bg-background/80 backdrop-blur supports-[backdrop-filter]:bg-background/60 md:hidden">
      <div className="flex h-14 items-center gap-3 px-4">
        <Link
          href="/dashboard"
          className="flex shrink-0 items-center gap-2 font-semibold"
        >
          <span className="flex size-7 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <FileText className="size-4" />
          </span>
        </Link>

        <NavLinks />

        <div className="ml-auto flex items-center gap-1.5">
          <LiveIndicator className="hidden sm:inline-flex" />
          <ThemeToggle />
          <SignOutButton />
        </div>
      </div>
    </header>
  );
}

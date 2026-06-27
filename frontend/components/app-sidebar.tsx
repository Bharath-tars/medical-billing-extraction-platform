"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  FileText,
  LayoutDashboard,
  ListChecks,
  Upload,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { LiveIndicator } from "@/components/live-indicator";
import { ThemeToggle } from "@/components/theme-toggle";
import { SignOutButton } from "@/components/sign-out-button";

const NAV: { href: string; label: string; icon: LucideIcon; hint: string }[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, hint: "Analytics & overview" },
  { href: "/jobs", label: "Jobs", icon: ListChecks, hint: "All documents" },
  { href: "/upload", label: "Upload", icon: Upload, hint: "New extraction" },
];

/** Persistent left navigation for the authenticated app (desktop). */
export function AppSidebar({ email }: { email?: string | null }) {
  const pathname = usePathname();

  return (
    <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r bg-sidebar text-sidebar-foreground md:flex">
      <Link
        href="/dashboard"
        className="flex h-16 items-center gap-2.5 border-b px-5"
      >
        <span className="flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm">
          <FileText className="size-5" />
        </span>
        <span className="flex flex-col leading-tight">
          <span className="text-sm font-semibold text-foreground">Billing Extraction</span>
          <span className="text-[11px] text-muted-foreground">Document intelligence</span>
        </span>
      </Link>

      <nav className="flex-1 space-y-1 p-3">
        {NAV.map(({ href, label, icon: Icon, hint }) => {
          const active = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "group flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                active
                  ? "bg-sidebar-primary text-sidebar-primary-foreground shadow-sm"
                  : "text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
              )}
            >
              <Icon className="size-4.5 shrink-0" />
              <span className="flex flex-col leading-tight">
                {label}
                <span
                  className={cn(
                    "text-[11px] font-normal",
                    active
                      ? "text-sidebar-primary-foreground/80"
                      : "text-muted-foreground",
                  )}
                >
                  {hint}
                </span>
              </span>
            </Link>
          );
        })}
      </nav>

      <div className="space-y-3 border-t p-3">
        <div className="flex items-center justify-between px-1">
          <LiveIndicator />
          <ThemeToggle />
        </div>
        {email && (
          <p className="truncate px-1 text-xs text-muted-foreground" title={email}>
            {email}
          </p>
        )}
        <SignOutButton className="w-full justify-start" />
      </div>
    </aside>
  );
}

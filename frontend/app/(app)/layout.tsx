import { redirect } from "next/navigation";

import { getServerSession } from "@/lib/api";
import { AppHeader } from "@/components/app-header";
import { AppSidebar } from "@/components/app-sidebar";
import { LiveJobsProvider } from "@/lib/live-jobs";
import { RuntimeEnv } from "@/lib/runtime-env";

export const dynamic = "force-dynamic";

/**
 * Authenticated shell for the dashboard, jobs, and upload routes.
 *
 * Gates access server-side (redirecting unauthenticated visitors), renders the shared header,
 * and mounts a single {@link LiveJobsProvider} so one SSE connection feeds every page and
 * survives client-side navigation between them.
 */
export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const session = await getServerSession();
  if (!session?.user) redirect("/login");

  return (
    <>
      <RuntimeEnv />
      <LiveJobsProvider>
        <div className="flex min-h-screen w-full">
          <AppSidebar email={session.user.email} />
          <div className="flex min-w-0 flex-1 flex-col">
            <AppHeader email={session.user.email} />
            <main className="flex-1 px-4 py-6 sm:px-6 sm:py-8 lg:px-10">
              <div className="mx-auto w-full max-w-6xl">{children}</div>
            </main>
          </div>
        </div>
      </LiveJobsProvider>
    </>
  );
}

import { redirect } from "next/navigation";

import { getServerSession } from "@/lib/api";

// Redirect-only entry point; never prerendered (depends on the request session).
export const dynamic = "force-dynamic";

export default async function Home() {
  const session = await getServerSession();
  redirect(session?.user ? "/dashboard" : "/login");
}

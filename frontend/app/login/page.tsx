import Link from "next/link";
import { redirect } from "next/navigation";

import { getServerSession } from "@/lib/api";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { LoginForm } from "./login-form";

export default async function LoginPage() {
  const session = await getServerSession();
  if (session?.user) redirect("/dashboard");

  return (
    <main className="flex flex-1 items-center justify-center p-6">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Sign in</CardTitle>
          <CardDescription>Access your billing extraction workspace.</CardDescription>
        </CardHeader>
        <CardContent>
          <LoginForm />
        </CardContent>
        <CardFooter className="justify-center text-sm text-muted-foreground">
          No account?&nbsp;
          <Link href="/signup" className="text-primary hover:underline">
            Create one
          </Link>
        </CardFooter>
      </Card>
    </main>
  );
}

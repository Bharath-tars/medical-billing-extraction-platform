"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { toast } from "sonner";

import { signIn } from "@/lib/auth-client";
import { refreshJwtCookie } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";

const DEMO_EMAIL = "demo@billing.dev";
const DEMO_PASSWORD = "Demo1234!";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") ?? "/dashboard";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"manual" | "demo" | null>(null);

  async function signInWith(creds: { email: string; password: string }, mode: "manual" | "demo") {
    setBusy(mode);
    const { error } = await signIn.email(creds);
    if (error) {
      setBusy(null);
      toast.error(error.message ?? "Sign in failed.");
      return;
    }
    // Mint the billing.jwt cookie before navigating so the first API call is authenticated.
    await refreshJwtCookie();
    setBusy(null);
    router.push(next);
    router.refresh();
  }

  return (
    <form onSubmit={(e) => (e.preventDefault(), signInWith({ email, password }, "manual"))}>
      <FieldGroup>
        <Field>
          <FieldLabel htmlFor="email">Email</FieldLabel>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="password">Password</FieldLabel>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Button type="submit" disabled={busy !== null}>
          {busy === "manual" && <Spinner data-icon="inline-start" />}
          Sign in
        </Button>

        <div className="relative py-1 text-center">
          <span className="relative z-10 bg-card px-2 text-xs text-muted-foreground">or</span>
          <span className="absolute inset-x-0 top-1/2 -z-0 border-t" />
        </div>

        <Button
          type="button"
          variant="outline"
          disabled={busy !== null}
          onClick={() => signInWith({ email: DEMO_EMAIL, password: DEMO_PASSWORD }, "demo")}
        >
          {busy === "demo" && <Spinner data-icon="inline-start" />}
          Explore the demo account
        </Button>
        <p className="text-center text-xs text-muted-foreground">
          Pre-loaded with processed documents · {DEMO_EMAIL} / {DEMO_PASSWORD}
        </p>
      </FieldGroup>
    </form>
  );
}

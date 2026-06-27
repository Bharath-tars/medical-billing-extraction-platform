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
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const { error } = await signIn.email({ email, password });
    if (error) {
      setBusy(false);
      toast.error(error.message ?? "Sign in failed.");
      return;
    }
    // Mint the billing.jwt cookie before navigating so the first API call is authenticated.
    await refreshJwtCookie();
    setBusy(false);
    router.push(next);
    router.refresh();
  }

  return (
    <form onSubmit={onSubmit}>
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
        <Button type="submit" disabled={busy}>
          {busy && <Spinner data-icon="inline-start" />}
          Sign in
        </Button>

        <p className="text-center text-xs leading-relaxed text-muted-foreground">
          Demo account — sign in with{" "}
          <span className="font-mono text-foreground">{DEMO_EMAIL}</span> /{" "}
          <span className="font-mono text-foreground">{DEMO_PASSWORD}</span> to explore preloaded
          documents, or create a new account.
        </p>
      </FieldGroup>
    </form>
  );
}

"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { NorthMark } from "@/components/shell/sidebar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { api, ApiError, errorMessage, unwrap } from "@/lib/api/client";

function Form() {
  const router = useRouter();
  const params = useSearchParams();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const email = String(form.get("email"));
    const password = String(form.get("password"));
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") {
        await unwrap(api.POST("/api/v1/auth/login", { body: { email, password } }));
      } else {
        const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata";
        await unwrap(
          api.POST("/api/v1/auth/register", {
            body: { email, password, display_name: String(form.get("display_name") ?? ""), timezone },
          }),
        );
      }
      const next = params.get("next");
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard");
      router.refresh();
    } catch (err) {
      setError(
        err instanceof ApiError && err.code === "signup_disabled"
          ? "Signup is closed on this deployment."
          : errorMessage(err),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="w-full max-w-sm p-8 shadow-[var(--shadow-elevated)]">
      <div className="mb-6">
        <div className="mb-5 flex items-center gap-2.5">
          <NorthMark className="size-9" />
          <span className="font-display text-lg font-medium tracking-tight text-text">North</span>
        </div>
        <h1 className="font-display text-2xl font-medium tracking-tight">
          {mode === "login" ? "Welcome back" : "Create your account"}
        </h1>
        <p className="mt-1 text-sm text-muted">
          {mode === "login" ? "Your goals, schedule, and focus in one place." : "First-time setup for this deployment."}
        </p>
      </div>
      <form onSubmit={submit} className="flex flex-col gap-4">
        {mode === "register" ? (
          <Field id="display_name" label="Name">
            <Input id="display_name" name="display_name" autoComplete="name" />
          </Field>
        ) : null}
        <Field id="email" label="Email">
          <Input id="email" name="email" type="email" autoComplete="email" required />
        </Field>
        <Field id="password" label="Password" hint={mode === "register" ? "At least 10 characters." : undefined}>
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            minLength={mode === "register" ? 10 : 1}
            required
          />
        </Field>
        {error ? <ErrorNote message={error} /> : null}
        <Button type="submit" loading={busy} className="mt-1 w-full justify-center">
          {mode === "login" ? "Sign in" : "Create account"}
        </Button>
      </form>
      <button
        type="button"
        className="mt-5 w-full cursor-pointer text-center text-xs text-muted transition-colors hover:text-text"
        onClick={() => {
          setMode(mode === "login" ? "register" : "login");
          setError(null);
        }}
      >
        {mode === "login" ? "First time here? Create the account" : "Already have an account? Sign in"}
      </button>
    </Card>
  );
}

export function LoginForm() {
  return (
    <Suspense>
      <Form />
    </Suspense>
  );
}

import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { LoginForm } from "@/features/me/login-form";
import { currentUser } from "@/lib/server/session";

export const metadata: Metadata = { title: "Sign in" };
export const dynamic = "force-dynamic";

export default async function LoginPage() {
  if (await currentUser().catch(() => null)) redirect("/dashboard");
  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center overflow-hidden bg-bg px-4 py-12">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-45"
        style={{
          backgroundImage: "radial-gradient(circle at 1px 1px, var(--border) 1px, transparent 0)",
          backgroundSize: "24px 24px",
        }}
      />
      <div className="relative z-10 flex w-full max-w-sm flex-col items-center gap-6">
        <LoginForm />
        <p className="text-center text-xs text-muted">
          Deterministic planning · Human-in-the-loop AI · One unified model
        </p>
      </div>
    </main>
  );
}

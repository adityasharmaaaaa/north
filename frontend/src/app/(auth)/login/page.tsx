import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { LoginForm } from "@/features/me/login-form";
import { currentUser } from "@/lib/server/session";

export const metadata: Metadata = { title: "Sign in" };
export const dynamic = "force-dynamic";

export default async function LoginPage() {
  if (await currentUser().catch(() => null)) redirect("/dashboard");
  return (
    <main className="flex min-h-dvh items-center justify-center bg-bg px-4">
      <LoginForm />
    </main>
  );
}

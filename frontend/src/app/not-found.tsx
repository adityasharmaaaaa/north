import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto mt-32 max-w-md px-4 text-center">
      <p className="text-sm text-muted">404</p>
      <h1 className="mt-2 text-lg font-semibold">This page doesn&apos;t exist</h1>
      <Link href="/dashboard" className="mt-6 inline-block text-sm text-accent hover:underline">
        Back to the Command Center
      </Link>
    </main>
  );
}

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { SystemStatus } from "@/features/system/system-status";
import { api } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

it("shows checks, jobs and recent errors", async () => {
  vi.spyOn(api, "GET").mockResolvedValue({
    data: {
      level: "warn",
      checks: [
        { name: "Database", level: "ok", detail: "PostgreSQL 18.4, 1 ms" },
        { name: "Redis", level: "warn", detail: "not reachable" },
      ],
      jobs: [
        {
          job: "notifications.run_all",
          every: "5 min",
          last_run_at: new Date().toISOString(),
          last_ok_at: null,
          last_ok: false,
          last_detail: null,
          runs_24h: 3,
          failures_24h: 1,
        },
        {
          job: "integrations.github_sync",
          every: "1 h",
          last_run_at: null,
          last_ok_at: null,
          last_ok: null,
          last_detail: null,
          runs_24h: 0,
          failures_24h: 0,
        },
      ],
      errors: [
        {
          at: new Date().toISOString(),
          method: "GET",
          path: "/api/v1/x",
          exc_type: "ValueError",
          message: "boom",
          request_id: "r1",
        },
      ],
      versions: { postgres: "18.4", schema: "0020" },
    },
    response: new Response(),
  } as never);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <SystemStatus />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Needs a look")).toBeInTheDocument();
  expect(screen.getByText("not reachable")).toBeInTheDocument();
  expect(screen.getByText(/failed/)).toBeInTheDocument();
  expect(screen.getByText("never")).toBeInTheDocument();
  expect(screen.getByText("ValueError")).toBeInTheDocument();
  expect(screen.getByText(/schema 0020/)).toBeInTheDocument();
});

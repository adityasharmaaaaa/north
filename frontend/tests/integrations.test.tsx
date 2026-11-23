import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { toEventInput } from "@/features/calendar/feed-map";
import { IntegrationsSettings } from "@/features/integrations/integrations-settings";
import { api } from "@/lib/api/client";

let search = new URLSearchParams();
vi.mock("next/navigation", () => ({ useSearchParams: () => search, useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => {
  vi.restoreAllMocks();
  search = new URLSearchParams();
});

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}
const ok = (data: unknown) => ({ data, response: new Response() }) as never;

const google = (over: object) => ({
  provider: "google",
  available: true,
  connected: false,
  account: null,
  status: null,
  last_sync_at: null,
  last_error: null,
  ...over,
});

describe("integrations", () => {
  it("offers to connect Google when it isn't", async () => {
    vi.spyOn(api, "GET").mockResolvedValue(ok([google({})]));
    const post = vi.spyOn(api, "POST").mockResolvedValue(ok({ url: "https://accounts.google.com/o/oauth2/v2/auth?x" }));
    const assign = vi.fn();
    Object.defineProperty(window, "location", { value: { ...window.location, assign }, writable: true });
    wrap(<IntegrationsSettings />);
    await userEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2/v2/auth?x"));
    expect(post.mock.calls[0]![0]).toBe("/api/v1/integrations/google/connect");
  });

  it("explains a server without Google set up", async () => {
    vi.spyOn(api, "GET").mockResolvedValue(ok([google({ available: false })]));
    wrap(<IntegrationsSettings />);
    expect(await screen.findByText(/Not set up on the server: add GOOGLE_CLIENT_ID/)).toBeInTheDocument();
  });

  it("lists calendars and saves which sync", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      Promise.resolve(
        path.endsWith("/settings")
          ? ok({
              calendars: [
                { id: "me@x", summary: "Me", primary: true, synced: true },
                { id: "team@x", summary: "Team", primary: false, synced: false },
              ],
              default_calendar: "me@x",
              push_new: true,
              work_blocks: true,
            })
          : ok([google({ connected: true, account: "me@x", status: "ok", last_sync_at: new Date().toISOString() })]),
      )) as never);
    const patch = vi
      .spyOn(api, "PATCH")
      .mockResolvedValue(ok({ calendars: [], default_calendar: "me@x", push_new: true, work_blocks: true }));
    wrap(<IntegrationsSettings />);
    expect(await screen.findByText("Connected")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("checkbox", { name: "Team" }));
    await waitFor(() => expect(patch.mock.calls[0]![1]).toEqual({ body: { synced: ["me@x", "team@x"] } }));
    expect(screen.getByRole("button", { name: /Sync now/ })).toBeEnabled();
  });

  it("shows a reconnect button when Google revoked access", async () => {
    vi.spyOn(api, "GET").mockResolvedValue(
      ok([google({ connected: true, status: "revoked", last_error: "Google no longer accepts this connection." })]),
    );
    wrap(<IntegrationsSettings />);
    expect(await screen.findByRole("button", { name: "Reconnect" })).toBeInTheDocument();
    expect(screen.getByText("Reconnect needed")).toBeInTheDocument();
  });

  it("marks synced events on the calendar", () => {
    const base = {
      id: "e1",
      type: "event",
      title: "Lunch",
      all_day: false,
      start_at: "2026-11-24T07:00:00Z",
      end_at: "2026-11-24T08:00:00Z",
      flexibility: "fixed",
    } as never;
    expect(toEventInput({ ...(base as object), synced_with: "google" } as never).classNames).toContain("ev-synced");
    expect(toEventInput(base).classNames).not.toContain("ev-synced");
  });
});

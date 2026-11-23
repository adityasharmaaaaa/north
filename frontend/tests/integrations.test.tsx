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

describe("github", () => {
  const gh = (over: object) => ({ ...google({}), provider: "github", ...over });

  it("connects with a token and links repos", async () => {
    let connected = false;
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      Promise.resolve(
        path.endsWith("/github/repos")
          ? ok([{ full_name: "me/thesis", html_url: "https://github.com/me/thesis", private: true, link_id: null }])
          : path.endsWith("/projects")
            ? ok([])
            : ok([google({}), gh(connected ? { connected: true, status: "ok", account: "me" } : {})]),
      )) as never);
    const post = vi.spyOn(api, "POST").mockImplementation(((path: string) => {
      connected = true;
      return Promise.resolve(ok(path.endsWith("/github") ? gh({ connected: true, account: "me" }) : {}));
    }) as never);
    wrap(<IntegrationsSettings />);
    await userEvent.type(await screen.findByLabelText("Personal access token"), "github_pat_0123456789abcdefghij");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    await waitFor(() =>
      expect(post.mock.calls[0]).toEqual([
        "/api/v1/integrations/github",
        { body: { token: "github_pat_0123456789abcdefghij" } },
      ]),
    );
    await userEvent.click(await screen.findByRole("button", { name: "Link" }));
    await waitFor(() =>
      expect(post.mock.calls.at(-1)).toEqual([
        "/api/v1/integrations/github/repos",
        { body: { full_name: "me/thesis" } },
      ]),
    );
  });

  it("shows a project's code activity and makes a task from an issue", async () => {
    const now = new Date().toISOString();
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      Promise.resolve(
        path.endsWith("/activity")
          ? ok({
              repos: [{ full_name: "me/thesis", html_url: "u", private: false }],
              commits_per_week: [
                { week_start: "2026-11-09", commits: 2 },
                { week_start: "2026-11-16", commits: 5 },
              ],
              open_prs: [],
              open_issues: [
                {
                  id: "i1",
                  repo: "me/thesis",
                  kind: "issue",
                  key: "7",
                  title: "Fix refs",
                  state: "open",
                  url: "u",
                  occurred_at: now,
                  task_id: null,
                },
              ],
              recent_commits: [],
            })
          : ok([gh({ connected: true, status: "ok" })]),
      )) as never);
    const post = vi.spyOn(api, "POST").mockResolvedValue(ok({}));
    const { ProjectCode } = await import("@/features/integrations/project-code");
    wrap(<ProjectCode projectId="p1" />);
    expect(await screen.findByText("#7 Fix refs")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Your commits per week" })).toHaveTextContent("5");
    await userEvent.click(screen.getByRole("button", { name: "Make a task from #7" }));
    expect(post.mock.calls[0]![0]).toBe("/api/v1/integrations/github/items/{item_id}/task");
  });
});

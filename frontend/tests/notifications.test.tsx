import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { urlBase64ToBytes } from "@/features/notifications/api";
import { NotificationBell } from "@/features/notifications/bell";
import { NotificationSettings } from "@/features/notifications/settings";
import { api } from "@/lib/api/client";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }) }));

afterEach(() => {
  vi.restoreAllMocks();
  push.mockReset();
});

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const ok = (data: unknown) => ({ data, response: new Response() }) as never;

describe("notifications", () => {
  it("decodes a base64url VAPID key", () => {
    expect(Array.from(urlBase64ToBytes("AQID_-8"))).toEqual([1, 2, 3, 255, 239]);
  });

  it("shows unread notifications and opens one", async () => {
    vi.spyOn(api, "GET").mockResolvedValue(
      ok({
        unread: 1,
        items: [
          {
            id: "n1",
            kind: "overdue_critical",
            urgency: "urgent",
            title: "Overdue and critical: Tax filing",
            body: "",
            link: "/tasks?task=t1",
            created_at: new Date().toISOString(),
            read_at: null,
          },
        ],
      }),
    );
    const post = vi.spyOn(api, "POST").mockResolvedValue(ok(undefined));
    wrap(<NotificationBell />);
    const bell = await screen.findByRole("button", { name: "Notifications, 1 unread" });
    await userEvent.click(bell);
    expect(await screen.findByText("Overdue and critical: Tax filing")).toBeInTheDocument();
    expect(screen.getByText("Urgent ·")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("menuitem", { name: /Tax filing/ }));
    expect(post.mock.calls[0]![0]).toBe("/api/v1/notifications/{notification_id}/read");
    expect(push).toHaveBeenCalledWith("/tasks?task=t1");
  });

  it("lets you choose channels per reminder", async () => {
    const prefs = {
      push_enabled: true,
      email_enabled: true,
      email: "me@example.com",
      digest_enabled: true,
      digest_time: "07:00:00",
      quiet_start: "22:00:00",
      quiet_end: "07:00:00",
      kinds: [
        {
          kind: "session_soon",
          label: "A work session is about to start",
          email_allowed: false,
          push: true,
          email: false,
        },
        {
          kind: "overdue_critical",
          label: "A critical task is overdue",
          email_allowed: true,
          push: true,
          email: true,
        },
        { kind: "digest", label: "Morning digest", email_allowed: true, push: false, email: true },
      ],
      push_available: false,
      email_available: true,
      vapid_public_key: null,
      devices: 0,
    };
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      Promise.resolve(path.endsWith("/devices") ? ok([]) : ok(prefs))) as never);
    const patch = vi.spyOn(api, "PATCH").mockResolvedValue(ok(prefs));
    wrap(<NotificationSettings />);
    expect(await screen.findByText(/Not set up on the server: run `make vapid`/)).toBeInTheDocument();
    expect(screen.getByLabelText("Quiet from")).toHaveValue("22:00");
    // Email is offered only for urgent reminders; the digest has its own switch.
    expect(screen.queryByLabelText("A work session is about to start: email")).toBeNull();
    expect(screen.queryByText("Morning digest", { selector: "td" })).toBeNull();
    await userEvent.click(screen.getByLabelText("A critical task is overdue: email"));
    await waitFor(() =>
      expect(patch.mock.calls[0]![1]).toEqual({
        body: { kinds: { overdue_critical: { push: true, email: false } } },
      }),
    );
  });
});

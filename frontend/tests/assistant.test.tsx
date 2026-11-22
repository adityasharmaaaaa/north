import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { linkHref, parseSse, sendMessage, withCitations, type LinkRef } from "@/features/assistant/api";
import { isPanelShortcut } from "@/features/assistant/assistant-panel";
import { ActionCard, Chat } from "@/features/assistant/chat";
import { api, ApiError } from "@/lib/api/client";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const note: LinkRef = { kind: "note", id: "n1", title: "Kafka basics", day: null };

function sse(events: object[]): string {
  return events.map((e) => `event: ${(e as { type: string }).type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
}

function streamOf(chunks: string[], keepOpen = false): Response {
  const enc = new TextEncoder();
  const body = new ReadableStream({
    start(c) {
      chunks.forEach((x) => c.enqueue(enc.encode(x)));
      if (!keepOpen) c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "content-type": "text/event-stream" } });
}

describe("assistant helpers", () => {
  it("parses complete events and keeps the unfinished rest", () => {
    const raw = sse([{ type: "text", text: "Hi" }]) + 'event: text\ndata: {"type":"te';
    const { events, rest } = parseSse(raw);
    expect(events).toEqual([{ type: "text", text: "Hi" }]);
    expect(rest).toBe('event: text\ndata: {"type":"te');
  });

  it("turns known citations into links and leaves the rest", () => {
    expect(withCitations("Per key [N1], see [N9] and [x].", { N1: note })).toBe("Per key [[N1]], see [N9] and [x].");
  });

  it("links each kind to its page", () => {
    expect(linkHref(note)).toBe("/notes/n1");
    expect(linkHref({ kind: "journal", id: "j", day: "2026-11-20" })).toBe("/journal/2026-11-20");
    expect(linkHref({ kind: "document", id: "d" })).toBe("/api/v1/documents/d/file");
    expect(linkHref({ kind: "task", id: "t" })).toBe("/tasks?task=t");
    expect(linkHref({ kind: "goal", id: "g" })).toBe("/goals/g");
  });

  it("recognises Ctrl/⌘ J only", () => {
    const k = (over: object) => ({ key: "j", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...over });
    expect(isPanelShortcut(k({ ctrlKey: true }))).toBe(true);
    expect(isPanelShortcut(k({ metaKey: true, key: "J" }))).toBe(true);
    expect(isPanelShortcut(k({}))).toBe(false);
    expect(isPanelShortcut(k({ ctrlKey: true, shiftKey: true }))).toBe(false);
  });

  it("streams events split across chunks and surfaces refusals as ApiError", async () => {
    const whole = sse([
      { type: "start", question_id: "q" },
      { type: "text", text: "Hello " },
      { type: "text", text: "there" },
    ]);
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(streamOf([whole.slice(0, 30), whole.slice(30)]));
    const seen: unknown[] = [];
    await sendMessage("c1", "hi", (e) => seen.push(e));
    expect(seen).toHaveLength(3);

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ code: "assistant_busy", detail: "Busy" }), { status: 409 }),
    );
    const err = await sendMessage("c1", "hi", () => {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("assistant_busy");
  });
});

describe("Chat", () => {
  function mockApi(messages: object[] = [], links: Record<string, LinkRef> = {}) {
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      Promise.resolve({
        data: path.endsWith("/status")
          ? { configured: true, model: "m", max_tool_calls: 8 }
          : { id: "c1", title: "t", pinned: false, archived: false, created_at: "", updated_at: "", messages, links },
        response: new Response(),
      })) as never);
  }

  it("shows a streamed reply with lookups and citation links", async () => {
    mockApi();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      streamOf(
        [
          sse([
            { type: "start", question_id: "q" },
            { type: "tool", name: "search_knowledge", label: "Notes: kafka", error: false },
            { type: "step" },
            { type: "text", text: "Ordering is per partition [N1]." },
          ]),
        ],
        true,
      ), // still streaming
    );
    wrap(<Chat conversationId="c1" onConversation={() => {}} />);
    const box = await screen.findByLabelText("Ask the assistant");
    await userEvent.type(box, "What about Kafka?{Enter}");
    expect(await screen.findByText("Notes: kafka")).toBeInTheDocument();
    expect(await screen.findByText(/Ordering is per partition/)).toBeInTheDocument();
    const [url, init] = vi.mocked(fetch).mock.calls[0]!;
    expect(url).toBe("/api/v1/assistant/conversations/c1/messages");
    expect(JSON.parse(init!.body as string)).toEqual({ text: "What about Kafka?" });
  });

  it("renders kept messages with citations as links", async () => {
    mockApi(
      [
        { id: "1", role: "user", text: "Kafka?", created_at: "" },
        {
          id: "2",
          role: "assistant",
          text: "Per key [N1].",
          tool_calls: [{ name: "search_knowledge", label: "Notes: kafka" }],
          status: "ok",
          created_at: "",
        },
        { id: "3", role: "assistant", text: "", status: "error", error: "The AI declined", created_at: "" },
      ],
      { N1: note },
    );
    wrap(<Chat conversationId="c1" onConversation={() => {}} />);
    expect(await screen.findByRole("link", { name: "Kafka basics" })).toHaveAttribute("href", "/notes/n1");
    expect(screen.getByText("The AI declined")).toBeInTheDocument();
  });

  it("creates the conversation on the first question", async () => {
    mockApi();
    const post = vi.spyOn(api, "POST").mockResolvedValue({
      data: { id: "new1", title: "t", pinned: false, archived: false, created_at: "", updated_at: "" },
      response: new Response(),
    } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(streamOf([sse([{ type: "text", text: "ok" }])]));
    const onConversation = vi.fn();
    wrap(<Chat conversationId={null} onConversation={onConversation} />);
    await userEvent.click(await screen.findByRole("button", { name: "What should I focus on today?" }));
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(onConversation).toHaveBeenCalledWith("new1"));
    expect(post).toHaveBeenCalled();
    expect(vi.mocked(fetch).mock.calls[0]![0]).toBe("/api/v1/assistant/conversations/new1/messages");
  });
});

describe("ActionCard", () => {
  const base = {
    id: "a1",
    kind: "update_task",
    summary: "Update task “Write report”",
    preview: [
      { label: "Priority", before: "medium", after: "high" },
      { label: "Due", before: null, after: "Fri 04 Jan 2030, 17:00" },
    ],
    status: "proposed" as const,
    result: null,
    error: null,
    code: null,
    created_at: "2026-11-23T10:00:00Z",
    decided_at: null,
  };

  it("shows the diff and links to the result after approval", async () => {
    const post = vi.spyOn(api, "POST").mockResolvedValue({
      data: {
        ...base,
        status: "approved",
        decided_at: "2026-11-23T10:01:00Z",
        result: { kind: "task", id: "t1", href: "/tasks?task=t1", label: "Open task" },
      },
      response: new Response(),
    } as never);
    wrap(<ActionCard action={base} />);
    const card = screen.getByRole("region", { name: "Update task “Write report”" });
    expect(card).toHaveTextContent("medium");
    expect(card).toHaveTextContent("high");
    expect(screen.getByText("none")).toBeInTheDocument(); // the due date before
    expect(screen.getByText("Needs approval")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(post.mock.calls[0]![0]).toBe("/api/v1/assistant/actions/{action_id}/approve");
    expect(await screen.findByRole("link", { name: /Open task/ })).toHaveAttribute("href", "/tasks?task=t1");
    expect(screen.getByText("Done")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("explains a stale action and can be dismissed", async () => {
    vi.spyOn(api, "POST").mockResolvedValue({
      data: { ...base, id: "a2", status: "rejected", decided_at: "2026-11-23T10:01:00Z" },
      response: new Response(),
    } as never);
    const { rerender } = wrap(
      <ActionCard action={{ ...base, status: "stale", code: "action_stale", error: "The task changed." }} />,
    );
    expect(screen.getByText("Out of date")).toBeInTheDocument();
    expect(screen.getByText("The task changed.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();

    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <ActionCard action={{ ...base, id: "a2" }} />
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(await screen.findByText("Dismissed")).toBeInTheDocument();
  });

  it("shows proposals as they stream in", async () => {
    vi.spyOn(api, "GET").mockImplementation(((path: string) =>
      Promise.resolve({
        data: path.endsWith("/status")
          ? { configured: true, model: "m", max_tool_calls: 8 }
          : {
              id: "c1",
              title: "t",
              pinned: false,
              archived: false,
              created_at: "",
              updated_at: "",
              messages: [],
              links: {},
            },
        response: new Response(),
      })) as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      streamOf(
        [
          sse([
            {
              type: "action",
              action: {
                ...base,
                kind: "create_task",
                summary: "Create task “Renew passport”",
                preview: [{ label: "Title", value: "Renew passport" }],
              },
            },
          ]),
        ],
        true,
      ),
    );
    wrap(<Chat conversationId="c1" onConversation={() => {}} />);
    await userEvent.type(await screen.findByLabelText("Ask the assistant"), "passport{Enter}");
    expect(await screen.findByRole("region", { name: "Create task “Renew passport”" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CommandPalette, fuzzyMatch, isPaletteShortcut } from "@/components/shell/command-palette";
import { QuickAddProvider } from "@/components/shell/quick-add";
import { api } from "@/lib/api/client";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  vi.restoreAllMocks();
  push.mockReset();
});

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <QuickAddProvider>{ui}</QuickAddProvider>
    </QueryClientProvider>,
  );
}

const results = {
  query: "graph",
  items: [
    { kind: "note", id: "n1", title: "Graphs: BFS", subtitle: "technical", href: "/notes/n1" },
    { kind: "task", id: "t1", title: "Graph homework", subtitle: "todo", href: "/tasks?task=t1" },
  ],
};

describe("command palette", () => {
  it("matches every word in any order", () => {
    expect(fuzzyMatch("Start a focus session", "focus start")).toBe(true);
    expect(fuzzyMatch("New task", "goal")).toBe(false);
    expect(fuzzyMatch("Anything", "")).toBe(true);
  });

  it("knows its shortcut", () => {
    expect(isPaletteShortcut({ key: "k", ctrlKey: true, metaKey: false, altKey: false })).toBe(true);
    expect(isPaletteShortcut({ key: "K", ctrlKey: false, metaKey: true, altKey: false })).toBe(true);
    expect(isPaletteShortcut({ key: "k", ctrlKey: false, metaKey: false, altKey: false })).toBe(false);
  });

  it("opens with Ctrl+K, searches, and runs the highlighted item with Enter", async () => {
    const get = vi.spyOn(api, "GET").mockResolvedValue({ data: results, response: new Response() } as never);
    wrap(<CommandPalette />);
    await userEvent.keyboard("{Control>}k{/Control}");
    const box = await screen.findByRole("combobox", { name: "Search or run a command" });
    expect(screen.getByRole("option", { name: /New task/ })).toBeInTheDocument();

    await userEvent.type(box, "graph");
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith("/api/v1/search", { params: { query: { q: "graph", limit: 12 } } }),
    );
    const first = await screen.findByRole("option", { name: /Graphs: BFS/ });
    expect(first).toHaveAttribute("aria-selected", "true");
    expect(box).toHaveAttribute("aria-activedescendant", first.id);
    expect(screen.getByRole("option", { name: /Ask the assistant: “graph”/ })).toBeInTheDocument();

    await userEvent.keyboard("{ArrowDown}");
    expect(screen.getByRole("option", { name: /Graph homework/ })).toHaveAttribute("aria-selected", "true");
    await userEvent.keyboard("{Enter}");
    expect(push).toHaveBeenCalledWith("/tasks?task=t1");
    await waitFor(() => expect(screen.queryByRole("combobox")).toBeNull());
  });

  it("filters pages by name and opens from the header button event", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({ data: { query: "", items: [] }, response: new Response() } as never);
    wrap(<CommandPalette />);
    act(() => {
      window.dispatchEvent(new Event("open-command-palette"));
    });
    const box = await screen.findByRole("combobox");
    await userEvent.type(box, "fitness");
    const option = await screen.findByRole("option", { name: /Fitness/ });
    await userEvent.click(option);
    expect(push).toHaveBeenCalledWith("/fitness");
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Markdown, parseBlocks } from "@/components/ui/markdown";
import { addDays, draftFrom, fillSeries, sameDraft } from "@/features/journal/text";
import { LinkTextarea } from "@/features/notes/link-textarea";
import { QuickCapture } from "@/features/notes/quick-capture";
import { folderTree, insertLink, linkQueryAt, splitMarks } from "@/features/notes/text";
import { api } from "@/lib/api/client";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("note text helpers", () => {
  it("splits search snippets into marked parts", () => {
    expect(splitMarks("a ⟪GIN⟫ index on ⟪search⟫")).toEqual([
      { text: "a ", mark: false },
      { text: "GIN", mark: true },
      { text: " index on ", mark: false },
      { text: "search", mark: true },
    ]);
    expect(splitMarks("plain")).toEqual([{ text: "plain", mark: false }]);
    expect(splitMarks("open ⟪end")).toEqual([
      { text: "open ", mark: false },
      { text: "end", mark: true },
    ]);
  });

  it("finds and completes an unfinished [[ link at the caret", () => {
    const text = "See [[Dij and more";
    expect(linkQueryAt(text, 9)).toBe("Dij");
    expect(linkQueryAt("See [[Done]] x", 14)).toBeNull();
    expect(linkQueryAt("no link", 7)).toBeNull();
    expect(insertLink(text, 9, "Dijkstra")).toEqual({ text: "See [[Dijkstra]] and more", caret: 16 });
    // A `]]` already typed after the caret is reused, not doubled.
    expect(insertLink("[[Hea]]", 5, "Heaps")).toEqual({ text: "[[Heaps]]", caret: 9 });
  });

  it("orders folders as a tree with depth", () => {
    const f = (id: string, name: string, parent_id: string | null = null) => ({ id, name, parent_id, note_count: 0 });
    const tree = folderTree([f("b", "Zeta"), f("a", "Alpha"), f("c", "Child", "b"), f("d", "Deep", "c")]);
    expect(tree.map((n) => [n.name, n.depth])).toEqual([
      ["Alpha", 0],
      ["Zeta", 0],
      ["Child", 1],
      ["Deep", 2],
    ]);
  });
});

describe("markdown maths, code and note links", () => {
  it("parses display maths and code languages", () => {
    const blocks = parseBlocks("$$E = mc^2$$\n\n$$\n\\int_0^1 x\\,dx\n$$\n\n```python\nprint(1)\n```");
    expect(blocks).toEqual([
      { kind: "math", text: "E = mc^2" },
      { kind: "math", text: "\\int_0^1 x\\,dx" },
      { kind: "code", text: "print(1)", lang: "python" },
    ]);
  });

  it("renders inline maths with KaTeX but leaves prices alone", () => {
    const { container } = render(<Markdown source={"Area is $\\pi r^2$ and it costs $5 and $10."} />);
    expect(container.querySelectorAll(".katex")).toHaveLength(1);
    expect(container.textContent).toContain("costs $5 and $10.");
  });

  it("doesn't let maths inject links or markup", () => {
    const { container } = render(<Markdown source={"$\\href{javascript:alert(1)}{x}$ $<img src=x>$"} />);
    expect(container.querySelector("a")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
  });

  it("hands [[links]] to the renderer it is given", () => {
    render(
      <Markdown
        source={"Uses [[Dijkstra]] and [[Graph basics|graphs]]. `[[not a link]]`"}
        wikiLink={(title, label) => <a href={`/n/${title}`}>{label}</a>}
      />,
    );
    expect(screen.getByRole("link", { name: "Dijkstra" })).toHaveAttribute("href", "/n/Dijkstra");
    expect(screen.getByRole("link", { name: "graphs" })).toHaveAttribute("href", "/n/Graph basics");
    expect(screen.getByText("[[not a link]]").tagName).toBe("CODE");
  });
});

describe("[[ autocomplete", () => {
  it("suggests titles and inserts the picked one", async () => {
    const get = vi.spyOn(api, "GET").mockResolvedValue({
      data: [
        { id: "n1", title: "Dijkstra", kind: "technical" },
        { id: "n2", title: "Dynamic programming", kind: "technical" },
      ],
      response: new Response(),
    } as never);
    function Harness() {
      const [v, setV] = useState("");
      return <LinkTextarea id="body" aria-label="Body" value={v} onChange={setV} />;
    }
    wrap(<Harness />);
    const user = userEvent.setup();
    const box = screen.getByRole("combobox", { name: "Body" });
    await user.type(box, "See [[[[D");
    await waitFor(() => expect(screen.getByRole("option", { name: "Dijkstra" })).toBeInTheDocument());
    expect(get).toHaveBeenCalledWith("/api/v1/notes/titles", { params: { query: { q: "D" } } });
    await user.keyboard("{ArrowDown}{Enter}");
    expect(box).toHaveValue("See [[Dynamic programming]]");
    expect(screen.queryByRole("option")).toBeNull();
  });
});

describe("quick capture", () => {
  it("saves the text as a quick note and clears the box", async () => {
    const post = vi.spyOn(api, "POST").mockResolvedValue({
      data: { id: "n1", title: "Call the bank" },
      response: new Response(),
    } as never);
    wrap(<QuickCapture recent={[]} />);
    const user = userEvent.setup();
    const box = screen.getByLabelText("Quick note");
    await user.type(box, "Call the bank");
    await user.click(screen.getByRole("button", { name: "Save note" }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/notes", { body: { body: "Call the bank", kind: "quick" } }),
    );
    await waitFor(() => expect(box).toHaveValue(""));
  });
});

describe("journal helpers", () => {
  it("adds days across months and years", () => {
    expect(addDays("2026-11-30", 1)).toBe("2026-12-01");
    expect(addDays("2027-01-01", -1)).toBe("2026-12-31");
  });

  it("fills a day per point, oldest first", () => {
    const filled = fillSeries([{ day: "2026-11-21", mood: 4, energy: 2 }], "2026-11-22", 3);
    expect(filled).toEqual([
      { day: "2026-11-20", mood: null, energy: null },
      { day: "2026-11-21", mood: 4, energy: 2 },
      { day: "2026-11-22", mood: null, energy: null },
    ]);
  });

  it("builds a draft from an entry and compares drafts", () => {
    const entry = {
      day: "2026-11-22",
      exists: true,
      accomplished: "Shipped",
      learned: null,
      challenges: null,
      grateful: null,
      thoughts: null,
      mood: 4,
      energy: null,
      priorities: [],
      updated_at: null,
    };
    const d = draftFrom(entry);
    expect(d.accomplished).toBe("Shipped");
    expect(d.learned).toBe("");
    expect(sameDraft(d, draftFrom(entry))).toBe(true);
    expect(sameDraft(d, { ...d, mood: 5 })).toBe(false);
  });
});

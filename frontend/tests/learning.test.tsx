import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { layoutGraph, NODE_W } from "@/features/learning/graph";
import { Markdown, parseBlocks } from "@/components/ui/markdown";
import {
  buildTree,
  indentMove,
  outdentMove,
  reorderMove,
  stepMove,
  subtreeIds,
  visibleNodes,
  type TreeTopic,
} from "@/features/learning/tree";

const t = (id: string, position: string, parent: string | null = null): TreeTopic => ({
  id,
  position,
  parent_topic_id: parent,
});

// a ─┬─ a1
//    └─ a2 ── a2x
// b
// c
const topics = [t("c", "c"), t("a", "a"), t("b", "b"), t("a2", "b", "a"), t("a1", "a", "a"), t("a2x", "a", "a2")];

describe("topic tree", () => {
  it("nests a flat list by parent and position", () => {
    const tree = buildTree(topics);
    expect(tree.map((n) => n.topic.id)).toEqual(["a", "b", "c"]);
    expect(tree[0]!.children.map((n) => n.topic.id)).toEqual(["a1", "a2"]);
    expect(visibleNodes(tree).map((n) => [n.topic.id, n.depth])).toEqual([
      ["a", 0],
      ["a1", 1],
      ["a2", 1],
      ["a2x", 2],
      ["b", 0],
      ["c", 0],
    ]);
  });

  it("hides children of collapsed topics and shows orphans at the top", () => {
    expect(visibleNodes(buildTree(topics), new Set(["a"])).map((n) => n.topic.id)).toEqual(["a", "b", "c"]);
    expect(buildTree([t("x", "a", "missing")])[0]!.depth).toBe(0);
  });

  it("turns a drag into a move among siblings only", () => {
    expect(reorderMove(topics, "a", "c")).toEqual({ parent_topic_id: null, after_id: "c" });
    expect(reorderMove(topics, "c", "a")).toEqual({ parent_topic_id: null, before_id: "a" });
    expect(reorderMove(topics, "a1", "b")).toBeNull();
    expect(reorderMove(topics, "a", "a")).toBeNull();
  });

  it("steps up and down, stopping at the ends", () => {
    expect(stepMove(topics, "b", 1)).toEqual({ parent_topic_id: null, after_id: "c" });
    expect(stepMove(topics, "b", -1)).toEqual({ parent_topic_id: null, before_id: "a" });
    expect(stepMove(topics, "a", -1)).toBeNull();
    expect(stepMove(topics, "c", 1)).toBeNull();
  });

  it("indents under the sibling above (last) and outdents after the parent", () => {
    expect(indentMove(topics, "b")).toEqual({ parent_topic_id: "a", after_id: "a2" });
    expect(indentMove(topics, "a")).toBeNull();
    expect(indentMove(topics, "a2")).toEqual({ parent_topic_id: "a1", after_id: null });
    expect(outdentMove(topics, "a2x")).toEqual({ parent_topic_id: "a", after_id: "a2" });
    expect(outdentMove(topics, "a")).toBeNull();
  });

  it("collects a subtree", () => {
    expect([...subtreeIds(topics, "a")].sort()).toEqual(["a", "a1", "a2", "a2x"]);
  });
});

describe("dependency graph layout", () => {
  const node = (id: string, prerequisites: string[] = []) => ({
    id,
    label: id,
    state: "ready" as const,
    prerequisites,
  });

  it("puts each topic one layer right of its deepest prerequisite", () => {
    const g = layoutGraph([node("a"), node("b", ["a"]), node("c", ["a", "b"]), node("d")]);
    const layer = Object.fromEntries(g.nodes.map((n) => [n.id, n.layer]));
    expect(layer).toEqual({ a: 0, b: 1, c: 2, d: 0 });
    expect(g.edges.map((e) => `${e.from}>${e.to}`).sort()).toEqual(["a>b", "a>c", "b>c"]);
    // Every edge points left to right.
    const x = new Map(g.nodes.map((n) => [n.id, n.x]));
    for (const e of g.edges) expect(x.get(e.to)!).toBeGreaterThan(x.get(e.from)! + NODE_W - 1);
  });

  it("orders a layer by its prerequisites' rows to avoid crossings", () => {
    // p1 is above p2; q depends on p2 and r on p1, so r should sit above q.
    const g = layoutGraph([node("p1"), node("p2"), node("q", ["p2"]), node("r", ["p1"])]);
    const row = Object.fromEntries(g.nodes.map((n) => [n.id, n.row]));
    expect(row.r).toBeLessThan(row.q!);
  });

  it("ignores unknown prerequisites and survives a cycle", () => {
    const g = layoutGraph([node("a", ["ghost"]), node("b", ["c"]), node("c", ["b"])]);
    expect(g.nodes).toHaveLength(3);
    expect(g.edges.some((e) => e.from === "ghost")).toBe(false);
    expect(g.width).toBeGreaterThan(0);
  });
});

describe("notes markdown", () => {
  it("parses headings, lists, quotes, code and paragraphs", () => {
    const blocks = parseBlocks(
      "# Title\n\nSome text\ncontinued\n\n- one\n- two\n\n1. first\n\n> quote\n\n```\nx = 1\n```",
    );
    expect(blocks.map((b) => b.kind)).toEqual(["h", "p", "ul", "ol", "quote", "code"]);
    expect(blocks[1]).toEqual({ kind: "p", text: "Some text continued" });
    expect(blocks[5]).toEqual({ kind: "code", text: "x = 1", lang: "" });
  });

  it("renders inline styles and only allows http(s) links", () => {
    render(<Markdown source={"**bold** and `code` [ok](https://example.com) [bad](javascript:alert(1)) <b>raw</b>"} />);
    expect(screen.getByText("bold").tagName).toBe("STRONG");
    expect(screen.getByText("code").tagName).toBe("CODE");
    expect(screen.getByRole("link", { name: "ok" })).toHaveAttribute("href", "https://example.com");
    expect(screen.queryByRole("link", { name: "bad" })).toBeNull();
    expect(screen.getByText(/<b>raw<\/b>/)).toBeInTheDocument();
  });
});

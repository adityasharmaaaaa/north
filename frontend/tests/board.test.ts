import { describe, expect, it } from "vitest";

import type { S } from "@/lib/api/client";
import { groupByStatus, placeCard } from "@/features/tasks/board";

const task = (id: string, status: S["TaskStatus"], sort_key: string) => ({ id, status, sort_key }) as S["TaskOut"];
const STATUSES = ["todo", "in_progress", "completed"] as const;
const cols = () =>
  groupByStatus(
    [task("a", "todo", "a"), task("b", "todo", "b"), task("c", "todo", "c"), task("x", "in_progress", "V")],
    STATUSES,
  );
const ids = (c: ReturnType<typeof cols>, s: string) => c[s]!.map((t) => t.id);

describe("kanban placement", () => {
  it("groups and sorts by sort_key bytewise", () => {
    const c = groupByStatus([task("2", "todo", "b"), task("1", "todo", "B")], STATUSES);
    expect(ids(c, "todo")).toEqual(["1", "2"]); // "B" < "b" in C collation
    expect(ids(c, "completed")).toEqual([]);
  });

  it("moves a card down within a column", () => {
    const p = placeCard(cols(), "a", "c")!;
    expect(ids(p.columns, "todo")).toEqual(["b", "c", "a"]);
    expect(p).toMatchObject({ status: "todo", afterId: "c", beforeId: null });
  });

  it("moves a card up within a column", () => {
    const p = placeCard(cols(), "c", "a")!;
    expect(ids(p.columns, "todo")).toEqual(["c", "a", "b"]);
    expect(p).toMatchObject({ afterId: null, beforeId: "a" });
  });

  it("moves across columns before the target card", () => {
    const p = placeCard(cols(), "b", "x")!;
    expect(ids(p.columns, "todo")).toEqual(["a", "c"]);
    expect(ids(p.columns, "in_progress")).toEqual(["b", "x"]);
    expect(p.columns.in_progress![0]!.status).toBe("in_progress");
    expect(p).toMatchObject({ status: "in_progress", afterId: null, beforeId: "x" });
  });

  it("drops onto an empty column", () => {
    const p = placeCard(cols(), "a", "col:completed")!;
    expect(ids(p.columns, "completed")).toEqual(["a"]);
    expect(p).toMatchObject({ status: "completed", afterId: null, beforeId: null });
  });

  it("ignores unknown ids", () => {
    expect(placeCard(cols(), "zzz", "a")).toBeNull();
  });
});

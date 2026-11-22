import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fmtBytes, hitHref, uploadDocument, type SearchHit } from "@/features/knowledge/api";
import { DocumentsPanel } from "@/features/knowledge/documents-panel";
import { KnowledgeResults } from "@/features/knowledge/search-results";
import { api, ApiError } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const hit = (over: Partial<SearchHit>): SearchHit => ({
  source_kind: "note",
  source_id: "n1",
  title: "Dijkstra",
  heading: null,
  snippet: "shortest ⟪paths⟫ with a heap",
  page: null,
  day: null,
  score: 0.03,
  similarity: 0.8,
  ...over,
});

describe("knowledge helpers", () => {
  it("links each hit to its source", () => {
    expect(hitHref(hit({}))).toBe("/notes/n1");
    expect(hitHref(hit({ source_kind: "journal", source_id: "j1", day: "2026-11-20" }))).toBe("/journal/2026-11-20");
    expect(hitHref(hit({ source_kind: "document", source_id: "d1", page: 4 }))).toBe(
      "/api/v1/documents/d1/file#page=4",
    );
    expect(hitHref(hit({ source_kind: "document", source_id: "d1" }))).toBe("/api/v1/documents/d1/file");
  });

  it("formats file sizes", () => {
    expect(fmtBytes(900)).toBe("900 B");
    expect(fmtBytes(2048)).toBe("2 KB");
    expect(fmtBytes(3.5 * 1024 * 1024)).toBe("3.5 MB");
  });

  it("uploads as multipart with the CSRF header and surfaces problem codes", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ code: "document_duplicate", detail: "Already uploaded" }), { status: 409 }),
      );
    const file = new File(["hello"], "a.txt", { type: "text/plain" });
    const err = await uploadDocument(file, { note_id: "n1" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("document_duplicate");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/documents");
    expect((init?.headers as Record<string, string>)["X-Requested-With"]).toBe("fetch");
    const body = init?.body as FormData;
    expect(body.get("note_id")).toBe("n1");
    expect((body.get("file") as File).name).toBe("a.txt");
  });
});

describe("KnowledgeResults", () => {
  it("shows one row per source with highlights, kind and page", async () => {
    const get = vi.spyOn(api, "GET").mockResolvedValue({
      data: {
        query: "paths",
        mode: "hybrid",
        hits: [
          hit({}),
          hit({ source_kind: "document", source_id: "d1", title: "Compilers", page: 2, snippet: "graph colouring" }),
          hit({ source_kind: "journal", source_id: "j1", title: "Journal 20 Nov 2026", day: "2026-11-20" }),
        ],
      },
      response: new Response(),
    } as never);
    wrap(<KnowledgeResults q="paths" />);
    const list = await screen.findByRole("list", { name: "Search results" });
    expect(list.querySelectorAll("li")).toHaveLength(3);
    expect(screen.getAllByText("paths", { selector: "mark" })).toHaveLength(2);
    expect(screen.getByText("Document · p. 2")).toBeInTheDocument();
    const doc = screen.getByRole("link", { name: /Compilers/ });
    expect(doc).toHaveAttribute("href", "/api/v1/documents/d1/file#page=2");
    expect(doc).toHaveAttribute("target", "_blank");
    expect(screen.getByRole("link", { name: /Journal 20 Nov/ })).toHaveAttribute("href", "/journal/2026-11-20");
    expect(get.mock.calls[0]![1]).toMatchObject({ params: { query: { q: "paths", mode: "hybrid" } } });
  });

  it("explains an empty result", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({
      data: { query: "x", mode: "hybrid", hits: [] },
      response: new Response(),
    } as never);
    wrap(<KnowledgeResults q="x" />);
    expect(await screen.findByText("Nothing close in meaning")).toBeInTheDocument();
  });
});

describe("DocumentsPanel", () => {
  it("lists attachments and uploads new files", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({
      data: [
        {
          id: "d1",
          title: "Paper",
          filename: "paper.pdf",
          kind: "pdf",
          mime_type: "application/pdf",
          byte_size: 2048,
          page_count: 12,
          status: "indexed",
          error: null,
          note_id: null,
          topic_id: "t1",
          project_id: null,
          chunk_count: 20,
          created_at: "2026-11-20T10:00:00Z",
          updated_at: "2026-11-20T10:00:00Z",
        },
      ],
      response: new Response(),
    } as never);
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify({ id: "d2", title: "Notes", status: "indexed" }), { status: 201 }),
      );
    wrap(<DocumentsPanel links={{ topic_id: "t1" }} title="Files" />);
    expect(await screen.findByRole("link", { name: "Paper" })).toHaveAttribute("href", "/api/v1/documents/d1/file");
    expect(screen.getByText("12 p · 2 KB")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Files" })).toBeInTheDocument();

    await userEvent.upload(screen.getByLabelText("Upload PDF or text files"), new File(["x"], "notes.md"));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect((fetchMock.mock.calls[0]![1]?.body as FormData).get("topic_id")).toBe("t1");
  });
});

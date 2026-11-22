# 0021 — Knowledge index: local embeddings, attachments on disk, hybrid search

**Status:** accepted (Phase 5, P5.2)

## Context
SPEC §13 asks for semantic search over notes and uploaded documents, and the assistant
(P5.3) needs to answer from your own notes. Phase 5 decisions 1 and 2 already chose local
embeddings (fastembed, bge-small-en-v1.5, 384 dimensions) and files on disk rather than in
Postgres.

## Decision
- **A `knowledge` module directly above `journal | notes`.** It owns `documents` and
  `embeddings`. Notes and the journal can't import it (or each other), so they describe what
  they saved as an `IndexSource` and call `app.shared.indexing.changed/removed`. `knowledge`
  registers those listeners at startup (the ADR 0001 hook pattern). `notes.ref_hooks.similar_notes`
  is registered the same way, so related notes can include neighbours by meaning.
- **One table of chunks for every source.** `embeddings` holds one row per chunk: source kind
  and id, chunk index, the heading path, the PDF page, the journal day, the text, its sha256,
  the vector and model name. It also has a generated, weighted `tsvector` (title A, heading B,
  text C). The rows are derived data: titles and days are display copies, and
  `make reindex` rebuilds them all from the sources. There is no foreign key to the source.
  Removal goes through the hooks, and the backfill drops orphans.
- **Chunks of ~300 words (~400 tokens), not ~800.** bge-small reads at most 512 tokens and
  silently truncates the rest, so 800-token chunks would leave their second half unsearchable
  by meaning. Markdown is split at headings first (not inside code fences), and the heading
  path ("Graphs / Shortest paths") is embedded with the chunk. Long sections become windows
  that overlap by 50 words and end at a paragraph break when one is near. PDF chunks keep the
  page they start on.
- **Re-index on save skips unchanged chunks.** A chunk keeps its vector when its text (with
  heading) and the model are unchanged, so editing one section of a long note embeds one chunk.
  An index failure is logged and never fails the save: the index lags until the next save or
  `make reindex`. Archiving a note removes it from the index; restoring brings it back.
- **Hybrid search by reciprocal rank fusion.** Two candidate lists of up to 40 chunks each
  (`ts_rank_cd` over `websearch_to_tsquery`, and cosine distance on the HNSW index) are merged
  with RRF (k = 60). The best chunk stands for its source. Vector neighbours count only within
  0.15 of the best similarity: bge rates unrelated text around 0.6, so a fixed threshold means
  little. Modes `keyword` and `semantic` use one list each. Snippets use `ts_headline` with the
  same markers as the notes search.
- **Uploads are processed inline.** The file is sniffed from its bytes (`%PDF-`, or UTF-8
  without NULs; markdown by extension), capped at `MAX_UPLOAD_MB` (25), de-duplicated by
  sha256 per user (409 `document_duplicate` with the existing id) and stored at
  `DATA_DIR/documents/<user>/<sha256>.<ext>`. pypdf and the embedder run in a worker thread
  in the request. At personal scale this takes seconds, and it avoids a pending state and a
  worker dependency, so the planned Celery task was not needed. A PDF without a text layer is
  kept as `failed` with the reason ("needs OCR"). Files are served inline with `nosniff`
  only to their owner.
- **Two embedders behind a Protocol.** `FastEmbedder` loads lazily and runs in a thread.
  `HashEmbedder` (hashed stemmed words and bigrams, normalised) is deterministic: tests use
  it, and `EMBEDDER=hash` works with no download. Voyage AI could be added the same way.

## Consequences
- Postgres needs the `vector` extension (the migration creates it). The Docker image and CI
  have it; Homebrew needs `brew install pgvector`.
- Backups now include `DATA_DIR` as a tarball beside the dump.
- Changing the embedding model re-embeds everything on the next reindex, because the model
  name is part of the reuse check. The column is fixed at 384 dimensions, so a model of
  another size needs a migration.
- Scanned PDFs are not searchable until OCR is added.

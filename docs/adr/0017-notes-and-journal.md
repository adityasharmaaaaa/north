# 0017 — Notes linked by title, and a journal that reads the day

**Status:** accepted (Phase 4, P4.2)

## Context
SPEC §13 asks for a knowledge base (notes with folders, tags, kinds, markdown, maths and code,
backlinks and search) and §16 for a daily reflection that ends with tomorrow's priorities.
Both are daily habits, so they must be quick, work without an API key, and copy nothing that
another module owns (ADR 0003, Phase 4 decision 4).

## Decision
- **Two modules, `notes` and `journal`, one layer above `learning | habits | projects`.** Notes
  can then carry a `project_id` (the engineering journal is the notes of kind `engineering` on
  a project, shown as a Journal tab on the project page), and the journal can read tasks,
  sessions and habits for its day summary.
- **Titles are unique per user (case-insensitive) and links resolve by title on read.**
  `note_links` stores `(from_note_id, target_title)`, rewritten from `[[Title]]` /
  `[[Title|label]]` whenever the body or title is saved (code spans and fences are ignored).
  Outgoing links are matched to notes by `lower(title)`; backlinks of a note are the link rows
  whose target equals its title. So a link to a note that doesn't exist yet starts working as
  soon as it is created, and nothing needs re-resolving. Renaming a note breaks links by the old
  title (as in a wiki); the preview shows them as "create this note" buttons. A note's own
  title in its body is not a backlink.
- **Related notes** are scored from shared tags (1 each) and a link in either direction (2),
  top 6, archived notes excluded. Semantic similarity waits for Phase 5 embeddings.
- **Full-text search is Postgres**: a stored generated `tsvector` (title weight A, body B,
  `english`) with a GIN index, queried with `websearch_to_tsquery` (so quotes and `-word` work),
  ranked by `ts_rank`, with `ts_headline` snippets. Matches are marked with `⟪…⟫`, not HTML,
  and the UI turns them into `<mark>`. A title substring (`ILIKE`) also matches, for half-typed
  words. Filters: kind, folder, tag, project, pinned, archived.
- **Quick capture** is `POST /notes` without a title: the first line of the body (markdown
  markers stripped) becomes the title, made unique with " (2)", " (3)"… An explicit title that
  clashes is a 409 `note_title_taken`. Folders form a tree; deleting one moves its notes and
  subfolders up a level (renaming a subfolder that would clash). Moving a folder into itself
  is `folder_cycle`.
- **Markdown** moved to `components/ui/markdown` (React elements, no HTML strings) and gained
  fenced-code languages, `[[links]]` through a renderer the caller supplies, and `$…$` /
  `$$…$$` maths through KaTeX, the one new dependency. KaTeX's output is the only injected
  HTML; it escapes its input and runs with `trust: false`, so a note can't produce links,
  scripts or styles through maths. Inline maths follows Pandoc's rule (no space inside the
  dollars, no digit after the closing one), so "$5 and $10" stays text.
- **The editor autosaves** title and body a second after typing stops, on ⌘S, and when you
  leave the note; metadata (kind, folder, project, tags, link, pin, archive) saves at once.
  The body is never copied into the activity log, only the fact that it changed.
- **One journal entry per local day**, written with an absolute `PUT /journal/{day}` (like
  habit logs). An entry with nothing in it is deleted, so it never counts toward the streak.
  Future days are `journal_future_day`. The five SPEC §16 prompts are text; mood and energy
  are 1–5 and live only here (decision 4). Reflection text stays out of the activity log.
- **Tomorrow's priorities are tasks**: up to three `journal_priorities` rows (entry, task,
  position). The next day's page and the dashboard "Journal" widget show them as real tasks,
  so ticking one off completes the task everywhere; deleted tasks drop out.
- **The day summary is read, never stored**: tasks completed that local day, focus minutes
  from done sessions, and habits whose count met the target. "Of N" habits is only shown for
  today, since which habits were due on a past day isn't kept. Workouts join the summary with
  fitness in P4.3.
- **Streaks and trends are computed**: the current streak ends today, or yesterday while
  today is still unwritten. `/journal/insights` gives the streak, longest streak, 7-day mood and
  energy averages and the per-day series for the chart.
- **Dictation** uses the browser's Web Speech API where it exists (a Dictate button per prompt;
  hidden elsewhere). Nothing is sent by the app; the browser's engine may use its vendor's
  service.

## Consequences
- Title uniqueness means two notes can't share a name; quick capture avoids the clash for you.
- No attachments or PDFs yet (they need `documents`, Phase 5), and no semantic search.
- Two new dashboard widgets, "Journal" and "Quick capture" (recent notes under the box). The
  sidebar's Knowledge Hub now opens `/notes`, and Journal has its own entry.

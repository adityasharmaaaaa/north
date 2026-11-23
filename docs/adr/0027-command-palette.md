# 0027 — Command palette

**Status:** accepted (Phase 6, P6.4)

## Decision
- **Ctrl/⌘ K anywhere** (or the header's Search button) opens one combobox. It holds:
  - actions: new task, goal, event or note, start focus, switch theme, and "ask the
    assistant" with the typed text;
  - every page;
  - your tasks, goals, projects, notes, topics and habits.
  It is keyboard-only capable and uses the ARIA combobox/listbox pattern: the input owns the
  focus, `aria-activedescendant` follows the arrow keys, Enter runs, and Esc closes.
- **Titles, not full text.** `GET /search` asks each module for its own matches
  (`quick_find` in its service, so ownership and archive rules stay where they live) and
  merges them. Ranking: an exact title, then a prefix, then a word starting with the text,
  then the text anywhere; ties go to the most recently touched. Open tasks come before
  closed ones. LIKE wildcards in the query are escaped. With no text it lists the most
  recently touched items of each kind. Full-text and meaning search stay on /notes
  (ADR 0021); the palette is for getting somewhere fast.
- Actions and pages are filtered on the client (every word, any order). Results are
  debounced by 120 ms.

# 0012 — Learning OS core: subjects, topic trees, prerequisites

**Status:** accepted (Phase 3, P3.2)

## Context
SPEC §7 asks for subjects broken into topics, with prerequisites, resources, notes,
confidence and a sense of what to study next. Study work must still go through the
planner, calendar and focus timer, which already own tasks and sessions (ADR 0003).

## Decision
- New `learning` module (layer between `planner` and `sessions`) owns `subjects`, `topics`
  (a tree via `parent_topic_id`, ordered by fractional `position`), `topic_prerequisites`
  (a DAG; cycles refused with `prerequisite_cycle` via `shared/graph.reaches`) and
  `learning_resources`.
- **Study work is ordinary tasks.** `tasks.topic_id` links a task to a topic; ad-hoc focus on
  a topic stores `work_sessions.topic_id` only when there is no task. A session's topic is
  `coalesce(task.topic_id, session.topic_id)`, never stored twice. `tasks` learns topic
  titles through `tasks.ref_hooks.topic_links`, registered in `main.create_app` (ADR 0001).
- Everything about progress is **computed on read**: topic state (`locked` while a
  prerequisite of the topic *or an ancestor* is unfinished, else `ready`, or `done`),
  study minutes and last-studied from completed/partial sessions, subject progress as
  completed / total topics, and average confidence.
- **Next up**: ready leaf topics (no unfinished subtopics) of non-archived subjects, ordered
  by subject position, then confidence (low first), then staleness (never studied first),
  at most three per subject, each with a plain-language reason.
- Deleting a topic lifts its subtopics to its parent and its resources to the subject;
  tasks and sessions keep existing without the link.
- GoalPilot can plan around a subject: the topic tree (keys `p1…`, no ids) goes to the model,
  drafted tasks carry `topic_id`, and approving links the subject to the new goal if it
  serves none yet.
- The dependency graph is a layered (longest-path) SVG layout with one barycentre pass,
  in `features/learning/graph.ts`; no graph library.
- Notes are Markdown rendered by a small in-house renderer that builds React elements
  (no HTML strings, http(s) links only).

## Consequences
- The planner, calendar and dashboard needed no changes: a study task is a task.
- P3.3 (cards, revisions) hangs off `topics`; due revisions will become "Revise: <topic>"
  tasks with `topic_id`, reusing this link.
- Toasts now take their colours from the token palette (sonner's `richColors` failed axe
  contrast checks once a toast was on screen during an audit).

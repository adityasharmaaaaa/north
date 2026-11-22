# 3. Planned time on events, actual time on sessions, due dates on tasks

Status: accepted (Phase 1)

## Decision
- **Task** is the only record of to-do work. It owns status and the due date.
- **CalendarEvent** owns planned time. A `work_block` event belongs to exactly one
  **WorkSession** (unique FK) and has `title IS NULL` (DB check): its title comes from the task.
- **WorkSession** owns what actually happened (`actual_minutes`, outcome).
- Due dates are shown on the calendar as virtual feed items, never written as events.
- Progress, health, planned and actual minutes are computed on read, never stored.
- A milestone implies its goal via a composite FK `(milestone_id, goal_id) → milestones(id, goal_id)`.

## Consequences
- Renaming or completing a task is reflected everywhere without sync code.
- Some reads aggregate (single SQL queries with indexes); add rollups only if p95 > 100 ms.
- Completing a task offers to cancel its future planned sessions; past sessions are history.

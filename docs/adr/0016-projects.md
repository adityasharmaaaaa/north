# 0016 — Projects: a thin record, everything else linked

**Status:** accepted (Phase 4, P4.1)

## Context
SPEC §10 asks for a workspace per technical project with tasks, milestones, bugs, development
hours, a progress timeline, and Kanban, list and timeline views. The app already has tasks,
goals with milestones, and sessions. The single-source-of-truth rule (ADR 0003) forbids copying
any of them into a project.

## Decision
- **A `projects` module beside `learning | habits`.** It owns only `projects` (name,
  description, `status` idea/active/paused/shipped/archived, repo and deploy URLs,
  `tech_stack text[]`, markdown objectives, area, palette `color`, position). Names are unique
  per user, case-insensitively.
- **Work points at the project.** `tasks.project_id` and `goals.project_id` are both nullable,
  with FK `ON DELETE SET NULL`, so deleting a project keeps its work and unlinks it.
  Tasks and goals sit below `projects`, so they validate and label the reference through
  `goals.ref_hooks.project_refs` (ADR 0001). An unknown or foreign project gives
  `project_not_found`. `GoalOut.project` and `TaskOut.project` carry a `ProjectRef`.
- **Bugs are tasks** (Phase 4 decision 1): `tasks.kind` is `task|bug` (VARCHAR + CHECK through
  `shared.models.str_enum`, so a new kind needs no type migration). The planner, the board and
  hours treat bugs like any task. A recurring task's next instance keeps its project and kind.
- **Milestones are the project's goals' milestones.** No new table: the project shows them
  ordered by target date, and `next_milestone` is the first pending or in-progress one.
- **Numbers are computed on read.** Progress is the estimate-weighted share of done tasks
  (`default_task_minutes` when a task has no estimate; archived tasks don't count). Open bugs
  are bugs not yet completed. Development hours are `actual_minutes` of sessions on the
  project's tasks: this local week, all time, and 12 Monday-to-Sunday weeks for the chart.
- **Planning:** `PlanRequest.project_id` scopes the planner to the project's tasks, and the page
  links to it ("Plan this project"), just as "Plan this goal" does.
- **UI:** `/projects` shows a card grid with Current, Shipped and Archived filters. `/projects/[id]`
  has Board (the existing Kanban filtered by project), List (open, open bugs, everything) and
  Timeline tabs. The Timeline draws milestones and dated tasks over whole weeks with today
  marked; the drawing is decorative and a list below carries the same items. The task and goal
  forms gain a project picker, and the task form a Task/Bug kind. Task rows show a bug badge
  and the project. A new "Active projects" dashboard widget appears for active projects only.

## Consequences
- No GitHub sync yet: the repo URL is a link. Commits and PRs come with integrations in Phase 6.
- The engineering journal arrives with notes in P4.2, as notes of kind `engineering` on a project.
- Fixing an axe finding on the Kanban card (the drag handle's `role="button"` sat on the `<li>`)
  improves the existing Tasks board too.

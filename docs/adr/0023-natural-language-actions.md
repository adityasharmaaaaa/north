# 0023 — Natural-language actions: proposals you approve

**Status:** accepted (Phase 5, P5.4)

## Context
Phase 5 decision 3: the assistant never writes directly; every change, even "log ₹200
coffee", is a card you approve. The project rule says AI never makes consequential changes
without a preview and approval, and every write records its actor.

## Decision
- **Nine write tools that only propose.** `create_task`, `update_task`, `create_note`,
  `log_expense`, `log_workout`, `add_event` (optionally repeating weekly), `add_habit`,
  `create_goal_draft` and `schedule_change`. They share the read tools' loop, limits and
  strict schemas.
- **The owning module validates.** Each write tool turns the model's arguments into the
  module's own schema: `TaskCreate`, `TaskPatch`, `NoteCreate`, `TxnCreate`,
  `RunCreate`/`WorkoutCreate`, `EventCreate`, `HabitCreate`, `DecomposeRequest`,
  `ChangeRequest`. The arguments are keys, local dates and times, and names (an account or
  category is matched by name). A validation error, an unknown key or a missing account goes
  back to the model as an error result, so it can fix the call or ask. Only a valid proposal
  becomes an `assistant_actions` row (status `proposed`). It shows in the chat as a card: the
  fields, or a before → after diff for an update. The model is told the change is waiting
  for approval, never that it is done.
- **Approval runs the module's normal service with actor `ai`** (`create_task(…, Actor.ai)`
  and so on). The module's own `activity_log` row records the change; finance and fitness
  writes gained an `actor` parameter for this. Approval runs inside a savepoint. If the
  service refuses, the action becomes `failed` with the reason and nothing is written.
  Approve and dismiss write their own `activity_log` row (actor `user`). An action is
  decided once (409 `action_decided`).
- **Stale targets.** An update stores a fingerprint of the task as proposed: `updated_at`
  plus the fields a proposal can change and `deleted_at`. If the task changed or was deleted
  by approval time, the action becomes `stale` (code `action_stale`) and nothing is applied;
  you ask again. `updated_at` alone was not enough, because `now()` doesn't change within one
  transaction.
- **Handoffs keep their own review.**
  - `create_goal_draft` approval runs GoalPilot's decomposition and links to the draft
    (`/goals/pilot?draft=`), where you edit and approve as usual.
  - `schedule_change` approval asks the planner for a proposal (actor `ai`) and links to
    `/planner`. The calendar only changes when you approve that proposal.
- **"Add swimming twice a week"** becomes a habit plus a repeating calendar block in free
  slots. `get_calendar` now also returns the free slots (30 min or longer) within your
  availability. The planner's structured changes only move goal and task work, so a habit's
  time is a weekly event (flexible, so the planner can work around it) rather than a
  `schedule_change`.
- **Ask from anywhere.** The header's New menu (on the dashboard and every page) has "Ask the
  assistant…", which opens the Ctrl/⌘ J panel.
- **End-to-end tests use a scripted assistant.** `ASSISTANT_SCRIPT` points at a JSON file of
  canned replies. It is refused when `ENV=production` and is used only by Playwright, which
  also runs the hash embedder. The real UI, API and approval path run end to end without a key.

## Consequences
- Deleting is not offered from chat. Destructive changes stay on their own pages.
- Proposals aren't editable in the card. You dismiss one and ask again in other words.
  Editing can be added later.
- Approving a goal draft makes a GoalPilot model call. If that fails (no key), the action is
  `failed` and you can retry from GoalPilot itself.

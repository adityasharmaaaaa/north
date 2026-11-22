# 0008 — GoalPilot decomposition produces drafts, not goals

**Status:** accepted (Phase 2, P2.2)

## Context
"I want to master PostgreSQL in 30 days" should become a goal with milestones and estimated
tasks. An LLM is the right tool to interpret that, but the app's rules say AI never makes
consequential changes without a preview and approval, and deterministic code has the last word.

## Decision
- New `goalpilot` module, layered between `dashboard` and `planner`. It calls Claude
  (`claude-opus-5-5`, structured outputs via `beta.messages.parse` into a Pydantic model,
  server-side refusal fallback) behind a small `Decomposer` interface; tests swap in a fake.
  The key (`ANTHROPIC_API_KEY`) exists only in backend settings. Without it the feature
  answers `503 ai_not_configured` and everything else keeps working.
- The model's answer is normalised by pure code (`goalpilot/draft.py`): estimates clamped to
  15–480 min, past dates dropped, milestone dates capped at the goal's, keys de-duplicated,
  unknown/self/cyclic dependency edges removed. A slightly-off answer becomes a usable draft.
- The result is stored as a `goal_drafts` row (plan as JSONB). The user edits it freely
  (`PUT …/plan`, validated by `DraftPlan`: unique keys, known deps, no cycles). Approval
  creates the goal, milestones, tasks and dependencies in one transaction through the normal
  `goals`/`tasks` services, tagged `source = ai`, activity actor `ai`.
- A milestone's target date becomes its tasks' all-day due date, so the planner can schedule
  toward it.
- Approval can ask the planner for a proposal for the new goal. That proposal still needs its
  own approval. If planning fails (no availability), the goal is kept and the reason is stored
  in `goal_drafts.schedule_error`.
- Every successful model call is recorded in `ai_runs` (prompt, context sent, raw output,
  tokens, latency, request id). Failed calls are logged, not stored: they would be rolled back
  with the request transaction.

## Consequences
- `anthropic` is a backend dependency. The call runs inside the request (≈10–60 s); moving it
  to a Celery job is P2.4 territory if that becomes a problem.
- The context sent to the model is the goal text plus today's date, timezone, weekly
  available minutes, work limits and active goal titles. No email, name or ids.

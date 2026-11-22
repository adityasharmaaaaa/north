# 0009 — Natural-language scheduling and what-if

**Status:** accepted (Phase 2, P2.3)

## Context
Commands such as "keep Sundays free", "move today's C++ session to tomorrow" or "what if I
take two days off?" should change or explain the schedule. ADR 0007 says the LLM only
produces *inputs* to the planner; ADR 0008 set the pattern of AI output → normalised draft
→ user approval.

## Decision
- The planner gains a closed set of **structured schedule changes** (`POST /planner/changes`):
  `keep_free`, `move_sessions`, `add_time`, `limit_load`, `finish_earlier`. They are validated
  (dates within 28 days, sessions/goals owned by the user, fixed blocks never moved) and
  turned into one normal proposal by a single engine run. They work without any AI.
- Existing sessions that must move are re-placed as single blocks kept near their old start
  and become `move` proposal items (`from_start_at/from_end_at` recorded). Approval refuses
  with `proposal_stale` if the block was moved, reviewed or deleted since, and moves the
  session's own block, so the session keeps its identity and history.
- The engine gains per-task windows, single (unsplit) blocks, a preferred start (penalised
  distance instead of "as early as possible") and per-day group caps. It stays deterministic.
- **What-if** (`POST /planner/what-if`) runs the engine on today's open work and on a
  hypothetical (days off, extra weekly work, deadlines brought forward) and compares per
  goal: placed/unplaced minutes, projected finish, on-track, plus time logged and planned per
  goal. Nothing is stored.
- **GoalPilot reads the command** (`POST /goalpilot/commands`). Claude sees a keyed context:
  goals `g1…`, open tasks `t1…`, upcoming sessions `s1…` with local times, and the next days by
  weekday. It sees no ids and no personal details. It returns a loose `LlmCommand` (intent
  change / what_if / unsupported). Pure code (`goalpilot/command.py`) maps keys back to ids,
  drops unknown references and out-of-range dates, clamps numbers, and notes what it dropped.
  A change becomes a pending proposal (actor `ai`); a what-if is simulated. Each call is
  audited in `ai_runs` (`kind = schedule_command`), at effort `low`.

## Consequences
- Changes apply to the planning window, not as standing rules: "keep Sundays free" clears the
  Sundays in the next weeks but does not edit availability. Recurring commitments ("gym five
  days a week") are reported as unsupported until recurring work blocks exist.
- Re-planning in the background (P2.4) can reuse `propose_changes` and the `move` action.

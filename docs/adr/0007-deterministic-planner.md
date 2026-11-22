# 0007 — Deterministic planner with proposals

**Status:** accepted (Phase 2)

## Context
GoalPilot must place work on the calendar without ever silently overwriting it, and the
results must be explainable and testable. An LLM is good at interpreting intent but cannot be
trusted to respect hard constraints.

## Decision
- Scheduling is a pure function (`planner/engine.py`) built on OR-Tools CP-SAT. Time is a
  15-minute grid; each task becomes ordered optional chunks; constraints are no-overlap with
  breaks, availability, daily/weekly caps, dependencies; deadlines are soft with a heavy
  penalty so impossible ones are *reported*, not silently dropped.
- The solver runs single-threaded with a fixed seed and a deterministic time budget, so the
  same input yields the same plan.
- Output is stored as a **proposal**. Approval re-validates against the live calendar and
  applies everything in one transaction through the existing `sessions.schedule_task` path,
  so the single-source-of-truth invariants (§3) still hold.
- Future LLM features produce *inputs* to this engine, never calendar writes.

## Consequences
- `ortools` is a backend dependency (~40 MB wheel).
- Planner-made sessions carry `source = ai` and activity actor `ai`, so later re-planning can
  distinguish them from hand-placed blocks.

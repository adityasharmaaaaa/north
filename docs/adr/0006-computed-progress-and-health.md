# 6. Deterministic, computed progress and a labeled health estimate

Status: accepted (Phase 1); health is replaced by a feasibility check in Phase 2

## Decision
Task weight = estimated minutes (fallback: the user's default, 30). Milestone progress is the
completed share of weight. Goal progress depends on its mode: tasks (blending in the mean of
supporting goals), manual, or metric (`(current − start)/(target − start)`, clamped).

Health compares progress with the elapsed share of `[start, target]`: on track within 10 pp,
at risk within 25 pp, otherwise (or past the target) off track. The UI labels it an estimate
and draws the expected position on the progress bar.

## Consequences
- Pure functions, unit-tested; no stored numbers to drift.
- The heuristic ignores how much free time is left — that is Phase 2's job.

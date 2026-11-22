# 1. Modular monolith with an acyclic module graph

Status: accepted (Phase 1)

## Context
One person's data across many domains (goals, tasks, calendar, later learning, fitness,
finance). Microservices would add operational cost with no benefit at this scale, but the
domains must stay separable as the app grows.

## Decision
One FastAPI app, one package per domain under `backend/app/modules/`. Modules call each other
only through `service.py`. The dependency graph is layered and enforced by import-linter in CI:

`dashboard → sessions → tasks | calendar → goals → auth → users → activity`

When a lower module needs numbers owned by a higher one (goal progress needs task weights;
task detail needs session minutes), the lower module declares a hook (`goals.stats_hooks`,
`tasks.session_hooks`) and the higher module registers an implementation at startup
(`register_hooks()` in `main.create_app`). Data flows up the graph without imports going up.

The one allowed upward import is `*.router → auth.deps`, so every router can authenticate.

## Consequences
- Modules can be tested and reasoned about in isolation; cycles are impossible.
- Hooks are a little indirect; they are registered in one place and covered by tests.

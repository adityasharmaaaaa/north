# 0022 — The assistant: a hosted tool loop over keyed, read-only tools

**Status:** accepted (Phase 5, P5.3)

## Context
SPEC §14 asks for an assistant that answers questions about your own life from your own
data. Phase 5 decision 4 put the loop on the Messages API in our own process, so tools are
plain calls into our services and data stays on the server. Decision 3 says the assistant
never writes directly. P5.3 is read-only; P5.4 adds proposed actions.

## Decision
- **A new `assistant` module at the top of the layering.** It owns
  `assistant_conversations` (title, pinned, archived, `refs`) and `assistant_messages`. It
  reads every other module through its services.
- **A manual loop, not the SDK tool runner.** We stream text to the browser and need
  per-turn limits, so we own the loop. Each call goes through `client.beta.messages.stream`:
  - `claude-opus-5-5`, adaptive thinking at effort `medium`;
  - `strict` tools and `tool_choice` left on `auto` (Opus 5.5 rejects forced tool use);
  - `fallbacks="default"` for safety declines, as in GoalPilot;
  - one cache breakpoint on the frozen system prompt (tools render before it, so they are
    cached too), plus top-level automatic caching for the growing conversation.
  The system prompt holds no date. The local time arrives as a `<context>` block on each
  user message, so the prefix stays byte-stable.
- **Eager input streaming is off.** Our tool inputs are a few fields, and leaving it off
  keeps the server's strict schema validation. Every input is still validated again by the
  tool's Pydantic model before it runs. Each tool's JSON schema is generated from that model,
  minus the keywords strict mode rejects (`minimum`, `maxLength`, `default`…), with
  `additionalProperties: false` on every object.
- **Keys instead of ids.** The model never sees a UUID. Every record a tool returns gets a
  short key per conversation (T3 task, G1 goal, P2 project, N4 note, D1 document, J2 journal
  entry), stored in `refs`. Results are minimal JSON: bookkeeping fields and empty values
  are dropped, lists capped at 25, strings at 600 characters, instants shown in local time,
  and the whole result at 12k characters. The model cites notes, documents and journal
  entries as `[N4]`; the UI renders those as links through `refs`. A key the model makes up
  fails to resolve and comes back as an error result. P5.4 names action targets by key.
- **Twelve read tools.** `get_briefing`, `search_tasks`, `list_goals`, `get_calendar`,
  `search_knowledge`, `learning_progress`, `project_summary`, `focus_trends`, `habit_stats`,
  `fitness_summary`, `finance_summary` and `what_if`. Each is a thin wrapper over existing
  read models. Planning questions go to the deterministic what-if, not to the model's own
  arithmetic.
- **Limits per turn.** At most 8 tool calls (`ASSISTANT_MAX_TOOL_CALLS`), 200k tokens across
  every call (`ASSISTANT_TURN_TOKEN_BUDGET`) and 120 s (`ASSISTANT_TIMEOUT_SECONDS`).
  - At a limit, each further call gets an error result telling the model to answer with what
    it has. If it asks again, those calls get errors too and the turn stops as `limited`.
    Every `tool_use` always has its result, so the history stays valid.
  - A refusal, a timeout or a cut-off tool call ends the turn as `error`.
- **Replay unchanged.** A reply keeps every API message of its turn (`steps`), including
  thinking blocks and their signatures, and later turns send them back byte for byte, as
  preserved thinking and the cache require. A failed turn is kept for display but left out
  of the history along with its question. History isn't trimmed: conversations are short
  and the context window is 1M.
- **Streaming over SSE on a POST.** The endpoint checks everything that can refuse first,
  so those refusals come back as ordinary problem+json errors: not configured, wrong owner,
  archived, or busy (`SELECT … FOR UPDATE NOWAIT` → 409 `assistant_busy`). It then streams
  `start`, `text`, `tool`, `step`, and finally `done` or `error`. It uses a request-scoped
  session (`auth.deps.StreamDB`): the app's usual function-scoped session would close before
  the stream runs. The turn's writes commit when the stream ends.
- **Audit.** Each turn writes one `ai_runs` row (kind `assistant_turn`) with the question,
  answer, tools, status, tokens and cache reads. Conversation create, rename, pin, archive and
  delete write `activity_log` rows.

## Consequences
- If the client disconnects mid-turn, the transaction rolls back and the turn is lost
  (tokens spent, nothing kept). That is acceptable for one person.
- The fake model in the tests covers routing, limits, replay and ownership. The Claude
  adapter is tested against a stubbed SDK stream (the request shape, usage and error
  mapping). Nothing in CI calls the real API.

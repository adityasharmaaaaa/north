# 0025 — Two-way Google Calendar sync

**Status:** accepted (Phase 6, P6.2)

## Context
Phase 6 decision 1: Google Calendar syncs both ways; work blocks go one way to a dedicated
calendar. The app must stay the source of truth for planning (one source of truth, the
deterministic planner). Google is where events also live on your phone.

## Decision
- **The models match one to one.**
  - A Google series (`recurrence` with an RRULE) is our series row.
  - A changed occurrence (`recurringEventId` + `originalStartTime`) is our exception row
    keyed by `original_start_at`.
  - A cancelled occurrence is an exception with `is_cancelled`. `EXDATE` lines become
    cancelled exceptions too.
  - Going out, an occurrence is addressed as Google's instance id
    `{series id}_{UTC start}` (`_{date}` for all-day).
- **The calendar module stays provider-neutral.**
  - New columns on `calendar_events` hold the remote copy: `external_provider`,
    `external_calendar_id`, `external_id`, `external_etag`, `external_updated_at` and
    `sync_state`.
  - An ORM hook (`calendar/sync.py`) marks every insert or update `pending`, whichever path
    made it: edits, drag and drop, the planner's blocks.
  - An integration's own writes run inside `sync_writes(db)`, so pulling a change never
    marks it pending again (no echo).
  - `calendar/external.py` applies an `ExternalEvent` (create, update, cancel series, single
    or occurrence) with actor `system`, and lists pending rows for the push.
  - `calendar` never imports `integrations`.
- **Push, then pull, every 2 minutes** (Celery beat, plus "Sync now").
  - Push: a linked row is patched with `If-Match` on its etag. A new event you create here
    goes to your default calendar if "add events I create here" is on; only events created
    after connecting are pushed. A deleted row is deleted there. An occurrence edit patches,
    or cancels, the Google instance. A work block goes to a "Command Center" calendar the
    app creates; it is never pulled back.
  - Pull: each linked calendar is read incrementally with its `syncToken`. The first read
    covers the last 60 days onward. On a 410 it does a full read and soft-deletes local
    copies Google no longer has. Series come before their occurrences, and an unchanged
    etag is a no-op.
- **Conflicts: the newer edit wins.** When a row changed on both sides, the push gets a 412.
  If Google's `updated` is newer, Google's version is applied and the replaced local edit is
  noted in the activity log; otherwise ours is sent again without the precondition. Pulling
  a remote change for a row with a pending local edit applies the same rule.
- **Credentials.**
  - OAuth web flow with `access_type=offline` and the `calendar` scope.
  - The `state` is a Fernet token with the user id, valid for 10 minutes; a different signed
    in user is refused.
  - Tokens are stored Fernet-encrypted with `ENCRYPTION_KEY`, and access tokens refresh on
    demand and on a 401.
  - When Google refuses the refresh token, the integration is marked `revoked` (recorded,
    not raised, so the job stops retrying) and Settings offers Reconnect.
  - Disconnect revokes the token, removes imported copies, and unlinks your own events
    (which stay).
- **Tests run against an in-memory Google** (etags, 412, sync tokens, 410, instance ids,
  cancelled stubs, paging, forced 401s). The HTTP client is only exercised in production.

## Consequences
- Edits to work blocks made in Google are overwritten by the next push. They belong to the
  app's plan.
- Changing a series' time drops its exceptions here (as before). Google keeps its own; the
  next pull reconciles them.
- Only the provider's RRULE line is kept; RDATE (rare) is ignored. Series with frequencies the
  app doesn't support (HOURLY and below) are skipped rather than mis-imported.
- In "Testing" status, Google's refresh tokens for this scope last 7 days. Set the OAuth
  app to "In production" (an unverified personal app is fine; you see a warning once) to stay
  connected.

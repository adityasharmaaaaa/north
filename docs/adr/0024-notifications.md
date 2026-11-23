# 0024 — Notifications: one table, deterministic rules, push and email as channels

**Status:** accepted (Phase 6, P6.1)

## Context
Phase 6 decision 3: browser push for what is due now, one morning email digest, an
immediate email only when something is urgent, quiet hours, and an in-app bell. Everything
the reminders need is already computed (sessions, deadlines, bills, habits, cards, plans).

## Decision
- **A `notifications` module below `assistant`.** It reads the other modules' services.
  Every notification is a row. The bell lists the rows, and each channel delivers from them
  and stamps `pushed_at` / `emailed_at`. Those stamps mean "decided" (sent, or not wanted),
  so a row is never handled twice.
- **Pure rules, run every 5 minutes.** `rules.candidates(facts, now, tz)` returns
  reminders with a `dedupe_key`, and inserts use `ON CONFLICT DO NOTHING`, so the job is
  idempotent. The rules:

  | Reminder | Fires | Dedupe key |
  |---|---|---|
  | Session starting | ≤ 10 min ahead | session + start |
  | Task due | ≤ 60 min ahead (timed tasks only) | task + due |
  | Overdue and critical | urgent; once a local day | task + day |
  | Due today with no time planned | urgent, from 09:00; only tasks with an estimate, still ahead, with no planned or logged time | task + day |
  | Bill due tomorrow | from 09:00 | bill + due date |
  | Review cards waiting | from 18:00 | day |
  | Habits left | from 20:00 | day |
  | Re-plan proposal ready | when one is waiting | proposal |

  A first version flagged every task due today, which emailed you about two-minute errands,
  so the "no time planned" rule was narrowed.
- **Delivery.**
  - Push goes to every subscribed browser when the kind wants it. Email goes only for urgent
    kinds, the digest and tests.
  - In quiet hours (default 22:00–07:00, wrapping midnight) nothing is pushed or emailed.
    The row waits and goes out when they end, unless it has been read or is older than 12
    hours.
  - The digest is created once a local day, from the digest time until three hours later
    (so a worker that was down doesn't send it at night). It is emailed with the briefing's
    facts.
  - Rows carry the run's clock, so holding and expiry agree with the rules.
- **Channels behind Protocols.**
  - Web Push uses VAPID keys from `make vapid`, through `pywebpush` in a thread. A 404 or 410
    deletes the subscription, as do five failures in a row.
  - Email uses the stdlib `smtplib` with STARTTLS (any SMTP provider; Gmail with an app
    password works).
  - Without keys or a host, a channel is off and Settings says so. Tests use fakes.
- **Preferences.** One row per user, with defaults when absent: per-kind push/email,
  channel switches, digest time, quiet hours and the address (the account email by
  default). The quiet hours have no server default, so clearing them sticks.
- **Frontend.**
  - `public/sw.js` shows pushes and opens their link in an existing tab.
  - The header bell polls every minute.
  - Settings › Notifications has channels, tests, timing, a per-kind table and devices.

## Consequences
- Push needs HTTPS outside localhost, which browsers require.
- The bell is polled, not pushed. That is fine for one person.
- Nothing is sent without the worker (`make worker`). The bell's "check" endpoint can run the
  rules on demand.

# 4. Recurring events expand on read; work blocks don't recur in Phase 1

Status: accepted (Phase 1)

## Decision
A series is one row with an RRULE (no DTSTART; the event's start + IANA timezone anchor it).
Occurrences are expanded on read with python-dateutil in the event's zone, so a 09:00 class
stays at 09:00 across DST. Each occurrence has a stable id `{series_id}:{original_start_utc}`.

Scoped edits: *this* writes an exception row keyed by `(recurrence_parent_id, original_start_at)`
(unique); *this and following* truncates the series with UNTIL and starts a new series; *all*
edits the series (dropping exceptions if the timing changed). All-day events use date columns
with an exclusive end.

Work blocks are always single instances (DB check), keeping session ↔ block 1:1. Recurring
study routines arrive with the Phase 2 scheduler as materialized blocks.

Fixed events are never moved without explicit confirmation (`confirm_fixed`), enforced by the API.

## Consequences
- No materialized occurrence table to keep in sync; reads are bounded to 62-day windows.
- Covered by unit, property-based (hypothesis) and API tests in IST and America/New_York.

# 5. FullCalendar (MIT plugins) for the calendar UI

Status: accepted after the M6 spike

## Decision
Use FullCalendar 6 with the MIT plugins only (daygrid, timegrid, list, interaction, luxon3).
The luxon plugin renders in the user's IANA timezone regardless of the browser's. It is themed
through CSS variables from the design tokens, rendered client-side only, and fed from the
single `/calendar/feed` endpoint. External task drag (Draggable) creates work sessions.

## Consequences
- Day/week/month/agenda views, drag/resize and mobile layouts without a custom grid.
- Its icon font is unlabeled, so the prev/next buttons use text glyphs with `buttonHints`
  (caught by the axe audit).
- Fallback if it ever blocks us: a custom time grid for the week view only.

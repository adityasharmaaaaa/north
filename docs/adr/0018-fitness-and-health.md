# 0018 — Fitness: typed once, computed on read

**Status:** accepted (Phase 4, P4.3)

## Context
SPEC §11 asks for workouts, runs, nutrition, water and a body log, with personal records,
charts and weekly targets. Everything is entered by hand (Phase 4 decisions 2 and 4: macros are
typed in, mood and energy stay in the journal), so the cost to watch is typing, and every
derived number must come from the rows the user typed.

## Decision
- **One `fitness` module beside `learning | habits | projects`.** It imports only `goals`,
  `users` and `activity`. The journal (above it) reads `fitness.day_facts` for the day summary
  (workout names, km run); the dashboard reads `fitness.today`.
- **Exercises are per user, with a starter library** of 22 common lifts, bodyweight moves and
  cardio, inserted the first time a user with no exercises lists them. An exercise with logged
  sets can't be deleted (`exercise_in_use`); it is archived. Kinds are `strength`,
  `bodyweight` (reps, optional added kg) and `cardio` (a time inside a workout).
- **Routines are an ordered list of exercises with target sets, reps and kg**, replaced as a
  whole list on save. A workout keeps a nullable `routine_id` (SET NULL), so deleting a routine
  keeps its workouts.
- **"Same as last time".** The workout payload gives, per exercise, the routine's targets and
  the sets of the most recent *earlier* workout with that exercise. The logger prefills the next
  set from last time's set at the same index, else the set just logged, else the routine
  target, so each set is typed once (or not at all: "Same as last time" logs the rest).
- **Records are computed, never stored.** Per exercise: heaviest weight, best estimated 1RM
  (Epley, `w·(1 + reps/30)`, a single is its own 1RM) and most reps. Per run: fastest pace over
  1, 5 and 10 km among runs at least that long. Each set and run carries `records`, the ones it
  broke against everything *before* it (ordered by workout start and set position, or by day),
  so editing or deleting history re-badges correctly. Nothing is a record until there is
  history to beat, so a first workout isn't covered in badges.
- **Days are local.** A workout's day is its start in the user's timezone, a meal's is its
  `eaten_at`; runs, water and the body log store a local `day`. Weeks are Monday to Sunday
  (as for habits). No future days or times (5-minute clock slack).
- **Water and the body log are absolute per-day PUTs** (unique per day, like habit logs); 0 ml
  or an empty body log removes the row. Measurements are `jsonb` cm by lower-cased name.
- **Targets live on `user_settings`** (`weekly_workout_target`, `weekly_run_km_target`,
  `daily_kcal_target`, `daily_protein_g_target`, `daily_water_ml_target`) and are edited
  through `/fitness/targets`, which also picks `workout_goal_id`. That goal gets
  `workout_adherence` (the habits rule over 30 days in whole weeks: a past week asks for the
  target, the current week counts only what's done, the window starts no earlier than the
  goal's start date) through `goals.stats_hooks.workout_adherence_by_goal`. Goal health takes
  the worse of habit and workout adherence and the timeline. A goal-deleted listener clears the
  link, since goals are soft-deleted.
- **Numbers as floats.** kg, macros and km use `numeric` columns read as floats
  (`asdecimal=False`) so the API returns JSON numbers.
- **Charts reuse `components/ui/chart.tsx`**, which gains a small SVG `LineChart` (pace with
  faster drawn higher, body weight with its 7-day average); every chart still carries its
  numbers as a hidden table.

## Consequences
- Records and "last time" read an exercise's whole set history. That is fine for one person
  (thousands of sets); if it ever isn't, cache per-exercise bests.
- A workout left open shows as "in progress" (and as Resume on the dashboard) for 18 hours.
- Apple Health or Garmin import waits for Phase 6 integrations.

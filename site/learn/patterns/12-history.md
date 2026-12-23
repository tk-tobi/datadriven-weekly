title: The past was overwritten
stage: Keep up with time
summary: The table shows how things are today. You need how they were in October.
hazards: rt_route_stale retimed rerouted version_ahead version_restated account_closed account_opened off_the_list badge_reissued badge_replaced raise_early raise_late left_staff
ask: ? 13/badge_reissued | One badge, two people. Whose hours are these?
ask: ? 12/off_the_list | The job is not on today's list. Did it ever exist?
---
A snapshot holds the present and forgets the rest. An employee who left is not on it. A price that rose yesterday looks as if it was always that high. Joining old events to a new snapshot rewrites history without a warning.

## How to spot it

Look for a table described as "the latest copy only". Then ask of each column you take from it: could this have been different on the day of the event?

## What to do

Save each night's snapshot with its date. Then join every event to the version in force when it happened.

```sql
WITH rates(employee, rate, rate_from) AS (VALUES
  ('E1', 19.00, DATE '2026-11-01'),
  ('E1', 19.75, DATE '2026-11-22')
),
weeks(employee, week_start) AS (VALUES
  ('E1', DATE '2026-11-15'),
  ('E1', DATE '2026-11-22')
)
SELECT weeks.week_start, rates.rate
FROM weeks
ASOF JOIN rates
  ON weeks.employee = rates.employee
 AND weeks.week_start >= rates.rate_from
ORDER BY weeks.week_start;
-- => 2026-11-15 | 19.00
-- => 2026-11-22 | 19.75
```

Two dates matter: when a change *takes effect* and when it was *written down*. A raise can be typed in two weeks early or a month late. Join on the date it takes effect.

You cannot save a snapshot you never saw. In week 13 the first copy landed before the first nightly run, and a second run in the evening was enough to catch it.

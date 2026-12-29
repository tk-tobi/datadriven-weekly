title: One row from many records
stage: Put records together
summary: A call, a trip or a shift arrives in parts, and no part is the whole answer.
hazards: partial_records two_nights changeover sparse_vehicle clicked sitelink_click click_cap filtered_live added_trip across_files keyed_late meal_break open_punch signs_in_later after_sign_out cut_off shared_ids in_progress
ask: ? 07/changeover | One trip, two starts, two vehicles. When did the trip start?
ask: ? 07/sparse_vehicle | The end row has no vehicle. Which one finished the trip?
---
The feed records events. The table wants things: a call, a trip, a day at work. You have to gather the events that belong together and decide what each one adds.

## How to spot it

Compare the grain of the input with the grain of the output. If the brief says "one row per call" and a call can be several lines, you are assembling. Then ask what happens when a part is missing, comes twice or comes last.

## What to do

Group by the thing, and pick each column with its own rule.

```sql
WITH reports(trip, event, happened, vehicle) AS (VALUES
  ('7885502', 'start', TIMESTAMP '2026-10-26 09:34', '1780'),
  ('7885502', 'start', TIMESTAMP '2026-10-26 09:50', '3015'),  -- a relief bus takes over
  ('7885502', 'end',   TIMESTAMP '2026-10-26 10:00', NULL)
)
SELECT
  trip,
  strftime(min(happened) FILTER (WHERE event = 'start'), '%H:%M') AS started,
  strftime(max(happened) FILTER (WHERE event = 'end'), '%H:%M') AS ended,
  arg_min(vehicle, happened) FILTER (WHERE event = 'start') AS vehicle
FROM reports
GROUP BY trip;
-- => 7885502 | 09:34 | 10:00 | 1780
```

Do not pair by counting, first with first and second with second. One forgotten event shifts every pair after it. Look at each event's neighbour instead: an OUT closes the IN right before it, or nothing.

A missing part is information. A trip with a start and no end is still a trip.

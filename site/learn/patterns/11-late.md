title: Data that comes late
stage: Keep up with time
summary: Tuesday's records arrive on Thursday, after Tuesday's job has run.
hazards: late_reads late_landing rail_late late_end feed_late serve_late late_file asia_late late_verdict scrap_late clock_offline held_offline no_accounts no_list_that_day
ask: ? 12/late_file | Compare the day of these reads with the time they were loaded. What would a job that runs at 05:00 see?
ask: ? 14/held_offline | When did this happen, and when did the server hear about it?
---
Every record has two times: when it happened and when you heard. Most pipelines are written as if the two were the same. They hold until a phone goes through a tunnel, or a copy job starts three hours late.

## How to spot it

Subtract one time from the other and look at the longest gaps. In the brief, watch for "still be running", "when it is back" and how many nights each table is kept.

## What to do

Ask for what is *new*, not for what is *today's*. Then merge it by key, so a late record updates the row it belongs to.

```sql
WITH landing(id, day, loaded_at) AS (VALUES
  ('a', DATE '2026-11-06', TIMESTAMP '2026-11-07 04:50'),
  ('b', DATE '2026-11-06', TIMESTAMP '2026-11-08 10:20'),  -- a day late
  ('c', DATE '2026-11-07', TIMESTAMP '2026-11-08 04:51')
),
already(id, loaded_at) AS (VALUES ('a', TIMESTAMP '2026-11-07 04:50'))
SELECT id
FROM landing
WHERE loaded_at > (SELECT max(loaded_at) FROM already)
ORDER BY id;
-- => b
-- => c
```

A filter on `day = '2026-11-07'` would have lost `b` for good. The landing deletes old files, so the first job in any batch week should copy everything it can see into a table of its own.

One trap remains. If several files are loaded at the same moment but become visible one after another, "newer than the newest I have" skips the slow ones. Reading a few hours further back and merging by key covers that.

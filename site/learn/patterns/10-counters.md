title: Counters that wrap and reset
stage: Put records together
summary: The machine reports a running count. You want what happened in between.
hazards: running_total running_count counter_wrap below_zero signed_wrap controller_restart missed_polls resumed moved_machine
ask: ? 12/signed_wrap | The count goes from 32,046 to −32,633. Did the machine unmake its parts?
ask: ? 12/controller_restart | The count drops from 22,882 to 343. What happened, and how many were made since?
---
A meter or a machine rarely says how much it did. It says how much it has done since it was installed. The answer is the difference between two readings, and the counter does not always go up.

## How to spot it

Look for a measure that climbs within one device. Then list every place it falls. A fall from near a power of two (32,767 or 65,535) is a wrap. A fall to near zero from anywhere else is a restart.

## What to do

Take each reading minus the one before it, and handle the two kinds of fall separately.

```sql
WITH reads(n, counter) AS (VALUES
  (1, 65000), (2, 65500),
  (3, 214),   -- wrapped past 65,535
  (4, 900),
  (5, 40)     -- lost power, counting from 0 again
),
steps AS (
  SELECT counter, lag(counter) OVER (ORDER BY n) AS previous FROM reads
)
SELECT sum(CASE
  WHEN previous IS NULL THEN 0
  WHEN counter >= previous THEN counter - previous
  WHEN previous > 60000 THEN counter + 65536 - previous
  ELSE counter
END) AS made
FROM steps;
-- => 1476
```

Never use the last reading minus the first: every reset in between breaks it. Drop failed polls before you start, because a reading of 0 with a bad quality flag looks exactly like a restart.

The first reading adds nothing by itself. It is where the count stood, not what was made.

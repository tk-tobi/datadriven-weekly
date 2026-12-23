title: The same record twice
stage: Put records together
summary: A sender that gets no reply sends again. Both copies arrive.
hazards: duplicates relanded resent retries ticket_twice second_collector double_tap stale_rt stale_verdict double_click
ask: ? 12/second_collector | Two machines report the same counts. How many are there?
ask: ? 07/relanded | Three rows. How many things happened?
---
Most pipelines promise to deliver each record *at least* once. That is a promise of duplicates. Counting them doubles a total, and emitting them costs two points a row.

## How to spot it

Compare `count(*)` with the number of distinct ids. Then check whether copies are identical or differ in one column, such as the load time. That tells you which one to keep.

## What to do

Decide what makes two records the same, decide which copy wins, and say both in the query.

```sql
WITH log(ticket, qty, booked_at, loaded_at) AS (VALUES
  ('T1', 12, '09:00', '2026-11-30'),
  ('T1', 12, '09:00', '2026-12-01'),  -- the same ticket, loaded again
  ('T2',  5, '09:30', '2026-12-01')
)
SELECT ticket, qty
FROM log
QUALIFY row_number() OVER (PARTITION BY ticket ORDER BY booked_at DESC, loaded_at DESC) = 1
ORDER BY ticket;
-- => T1 | 12
-- => T2 | 5
```

Beware of old news in a new file. A day sent again carries yesterday's version of a record that has since changed, so "last loaded wins" brings back the stale one. Order by when it *happened* first, and by load time only to break a tie.

In a stream you must remember what you have seen, and memory is limited. Keep the key alone, not the whole record.

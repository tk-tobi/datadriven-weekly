title: The answer changes later
stage: Keep up with time
summary: A click is billed, then ruled out, then cleared. All three are in the log.
hazards: estimates cancelled cancel_reversed flagged verdict_reversed scrap_reversed added_later struck_out wrong_button
ask: ? 12/scrap_reversed | Someone booked −5 scrap parts. Is that an error?
ask: ? 07/cancel_reversed | The trip was cancelled, and it also ran. Which is it?
---
Old systems do not edit a mistake. They write a second record that undoes the first. If you filter out the odd-looking one, or stop at the first answer, you keep the mistake.

## How to spot it

Look for negative amounts, for pairs of opposite words (`cancel` and `start`, `invalid` and `valid`) and for a separate table of edits. In the brief, watch for "fixed days later" and "reviewed".

## What to do

There are two kinds, and they need opposite treatment. For a **state**, the latest word wins. For an **amount**, everything adds up.

```sql
WITH verdicts(click, verdict, decided_at) AS (VALUES
  ('c1', 'invalid', 1),
  ('c1', 'valid',   2),  -- cleared on appeal
  ('c2', 'invalid', 1)
)
SELECT click, arg_max(verdict, decided_at) AS verdict
FROM verdicts
GROUP BY click
ORDER BY click;
-- => c1 | valid
-- => c2 | invalid
```

```sql
WITH scrap(job, qty) AS (VALUES ('J1', 12), ('J1', -5), ('J1', 6))
SELECT job, sum(qty) AS scrapped FROM scrap GROUP BY job;
-- => J1 | 13
```

Order by when the decision was made, not by when the file landed. And do not let a guess replace a fact: an estimate that arrives after the real reading is still only an estimate.

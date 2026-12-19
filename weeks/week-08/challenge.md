# The Auction

You're a data engineer at a search engine that shows a few ads above and below its results, each slot sold at auction the moment someone searches. Advertisers pay only for clicks, and the inventory team, which sells that ad space, needs 1 clean row per ad shown: whose it was, where it sat, and what it billed. Each night, a job copies 2 raw tables out of 2 systems. The ad server provides ad_events, a log with a row for every ad shown, every click on one, and every verdict its click-fraud filter reached about a click. Billing provides accounts, a nightly snapshot of the advertiser accounts that are open. Write the DAG that builds the inventory team's table of ads shown from 2026-10-09 to 2026-11-07; billing's month ended 2026-10-31.

The serving build, the click server and the fraud filter came from 3 teams, each with its own words and clock. An older serving build still runs on part of the fleet. The fraud filter keeps reviewing a click for days after it happens. Each data center ships its log on its own schedule. The copy job was patched under pressure more than once.

## Raw tables
2 raw tables, landed by a nightly copy job. Each column carries the type the ads serving team documented for it.

### ad_events
- A log: 1 row for every ad shown, every click and every fraud verdict.
- 1 file per UTC day, copied the next morning.
- Only the last 3 nights are kept.
- 285,128 rows in the full table.
  impression_id  TEXT   the ad server's id for the ad shown
  event          TEXT   serve, click, invalid or valid
  event_time     TEXT   microseconds since 1970, UTC
  customer_id    TEXT   the advertiser's account
  detail         TEXT   the slot for a serve, the price in micros for a click
  _loaded_at     TEXT   when the copy job began, UTC

Sample rows of the raw tables: ad_events, 12 rows, each a JSON array in column order
["impression_id", "event", "event_time", "customer_id", "detail", "_loaded_at"]
["A3ov7PHu5IgfPo0Zyfyqzw", "serve", "1791651772316560", "2598220763", "top-2", "2026-10-11 06:41:09+00"]
["A3ov7PHu5IgfPo0Zyfyqzw", "click", "1791651777948161", null, "150000", "2026-10-11 06:41:09+00"]
["A/X2M+b7uKAI6TG03JrKmw", "serve", "1791674228494362", "982-439-1134", "top-2", "2026-10-11 06:41:09+00"]
["A/f/P6q2S5lPvpOtJXqVjQ", "serve", "1791685187612900", "2338241382", "top-1", "2026-10-12 06:14:53+00"]
["A3ov7PHu5IgfPo0Zyfyqzw", "invalid", "1791745553633122", null, "SIVT", "2026-10-12 06:14:53+00"]
["A/hJHLpAczrO4yDYr1f03A", "serve", "1791921745569564", "0493754014", "top-3", "2026-10-14 13:46:00+00"]
["A/XyAfEyPi3EtpLCjAtMmg", "serve", "1792000518515180", "0493754014", "top-3", "2026-10-15 06:42:56+00"]
["A/XyAfEyPi3EtpLCjAtMmg", "serve", "1792000518515180", "0493754014", "top-3", "2026-10-15 06:42:56+00"]
["AtWrr3VSIyG18q8tuIbVYg", "serve", "1792089889255101", "0493754014", "top-1", "2026-10-16 06:30:30+00"]
["AtWrr3VSIyG18q8tuIbVYg", "click", "1792089897726901", "\\N", "250000", "2026-10-16 06:30:30+00"]
["A6Qwt/i1ySJpF1zZ5ba8FA", "serve", "1792098211059159", "2598220763", "top-1", "2026-10-16 06:30:30+00"]
["A+hcrTW1C3+O7oH0J1CYWA", "serve", "1792100501493691", "2338241382", "top-3", "2026-10-16 06:30:30+00"]
Landed on: 2026-10-10, 2026-10-10, 2026-10-10, 2026-10-11, 2026-10-11, 2026-10-14, 2026-10-14, 2026-10-14, 2026-10-15, 2026-10-15, 2026-10-15, 2026-10-15


### accounts
- A nightly snapshot of the advertiser accounts that are open.
- Only the latest copy is kept.
- 14,872 rows in the full table.
  customer_id    TEXT   the account, 123-456-7890
  time_zone      TEXT   the account's time zone, an IANA name
  currency_code  TEXT   the account's currency, ISO 4217
  _loaded_at     TEXT   when the copy was taken, UTC

Sample rows of the raw tables: accounts, 28 rows, each a JSON array in column order
["customer_id", "time_zone", "currency_code", "_loaded_at"]
["049-375-4014", "America/Chicago", "USD", "2026-10-10 06:27:26+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-10 06:27:26+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-10 06:27:26+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-10 06:27:26+00"]
["049-375-4014", "America/Chicago", "USD", "2026-10-11 06:00:43+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-11 06:00:43+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-11 06:00:43+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-11 06:00:43+00"]
["049-375-4014", "America/Chicago", "USD", "2026-10-12 05:35:20+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-12 05:35:20+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-12 05:35:20+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-12 05:35:20+00"]
["049-375-4014", "America/Chicago", "USD", "2026-10-13 06:18:35+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-13 06:18:35+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-13 06:18:35+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-13 06:18:35+00"]
["049-375-4014", "America/Chicago", "USD", "2026-10-14 05:42:25+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-14 05:42:25+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-14 05:42:25+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-14 05:42:25+00"]
["049-375-4014", "America/Chicago", "USD", "2026-10-15 05:45:20+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-15 05:45:20+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-15 05:45:20+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-15 05:45:20+00"]
["049-375-4014", "America/Chicago", "USD", "2026-10-16 05:49:47+00"]
["233-824-1382", "America/New_York", "USD", "2026-10-16 05:49:47+00"]
["259-822-0763", "Pacific/Honolulu", "USD", "2026-10-16 05:49:47+00"]
["982-439-1134", "America/Sao_Paulo", "BRL", "2026-10-16 05:49:47+00"]
Landed on: 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-10, 2026-10-10, 2026-10-10, 2026-10-10, 2026-10-11, 2026-10-11, 2026-10-11, 2026-10-11, 2026-10-12, 2026-10-12, 2026-10-12, 2026-10-12, 2026-10-13, 2026-10-13, 2026-10-13, 2026-10-13, 2026-10-14, 2026-10-14, 2026-10-14, 2026-10-14, 2026-10-15, 2026-10-15, 2026-10-15, 2026-10-15


## Target table: ad_impressions
The target table has exactly these columns.
  impression_id  text, KEY, not null   The ad server's id for the ad shown: 22 characters of base64. An ad on a search partner's site is the partner's, not ours: no row. A serve made with adtest on is a preview: no row. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  customer_id    text, not null   The advertiser's account: 10 digits, no dashes. TEXT. A number in this column is wrong.
  served_at      timestamp, not null   When the ad was shown, in UTC. TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close.
  served_date    text, not null   YYYY-MM-DD: the day the ad was shown, in the account's time zone. TEXT. A number in this column is wrong.
  slot           enum, nullable   top-1 to top-4 above the results, bottom-1 to bottom-3 below them. The ad server calls the block of ads above the results the mainline. One of: top-1, top-2, top-3, top-4, bottom-1, bottom-2, bottom-3. Anything else is null. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  clicked        bool, not null   1 if the ad was clicked, whatever the fraud filter later decided. INTEGER 1 or 0, nothing else.
  billed_micros  int, not null   The first 2 clicks with a price, summed, in micros of the account's currency. A click is billed 0 when the filter's latest verdict is invalid. The legacy click path logs a price the way an invoice prints it. INTEGER, not TEXT. '4' is wrong.
- This is the table the inventory team gets: exactly these columns, 1 row per key.
- After the DAG's last run, every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample input should produce.

## Notes from the inventory team
- A price is in micros, 1,000,000 to the unit, and a multiple of 10,000.
- An advertiser's day and month are those of the account's own time zone.
- An ad takes the zone of the latest copy before it, else of the first copy.
- A verdict reached after its click's month closed counts the month after.
- A click reaches the log through the link in the ad.

## The rows of the target table those sample rows should produce
{"slot": "top-2", "clicked": true, "served_at": "2026-10-10T17:02:52Z", "customer_id": "2598220763", "served_date": "2026-10-10", "billed_micros": 0, "impression_id": "A3ov7PHu5IgfPo0Zyfyqzw"}
{"slot": "top-2", "clicked": false, "served_at": "2026-10-10T23:17:08Z", "customer_id": "9824391134", "served_date": "2026-10-10", "billed_micros": 0, "impression_id": "A/X2M+b7uKAI6TG03JrKmw"}
{"slot": "top-1", "clicked": false, "served_at": "2026-10-11T02:19:47Z", "customer_id": "2338241382", "served_date": "2026-10-10", "billed_micros": 0, "impression_id": "A/f/P6q2S5lPvpOtJXqVjQ"}
{"slot": "top-3", "clicked": false, "served_at": "2026-10-13T20:02:25Z", "customer_id": "0493754014", "served_date": "2026-10-13", "billed_micros": 0, "impression_id": "A/hJHLpAczrO4yDYr1f03A"}
{"slot": "top-3", "clicked": false, "served_at": "2026-10-14T17:55:18Z", "customer_id": "0493754014", "served_date": "2026-10-14", "billed_micros": 0, "impression_id": "A/XyAfEyPi3EtpLCjAtMmg"}
{"slot": "top-1", "clicked": true, "served_at": "2026-10-15T18:44:49Z", "customer_id": "0493754014", "served_date": "2026-10-15", "billed_micros": 250000, "impression_id": "AtWrr3VSIyG18q8tuIbVYg"}
{"slot": "top-1", "clicked": false, "served_at": "2026-10-15T21:03:31Z", "customer_id": "2598220763", "served_date": "2026-10-15", "billed_micros": 0, "impression_id": "A6Qwt/i1ySJpF1zZ5ba8FA"}
{"slot": "top-3", "clicked": false, "served_at": "2026-10-15T21:41:41Z", "customer_id": "2338241382", "served_date": "2026-10-15", "billed_micros": 0, "impression_id": "A+hcrTW1C3+O7oH0J1CYWA"}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  ad_impressions:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: ad_impressions
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 08:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM ad_impressions   # after the last run, every cell scored

- About 300,000 raw rows across 2 raw tables, landed night by night
- 30 nights of landings; schedule: nightly runs the DAG 30 times, once a night at 08:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: ad_events keeps the last 3 nights; accounts holds the latest night's copy only
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Write the SQL you know: every dialect the problem pages accept is read here the same way
- Window functions, CTEs, JSON functions, date functions and the functions those dialects share are built in
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
30 nights, 2026-10-09 to 2026-11-07 (the window 2026-10-09 08:00:00 to 2026-11-08 08:00:00 UTC); `schedule: nightly` runs the DAG 30 times, once a night at 08:00 UTC (cron 0 8 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

## DAG settings (dag.yml)
- `dag: <name>`: A name for the DAG, shown above its picture.
- `schedule: nightly  (nightly | hourly | weekly | "0 */6 * * *")`: When the DAG runs, as Airflow reads it. Every instant the schedule names inside the landing's calendar is a run, oldest first. The whole calendar is simulated in seconds. nightly: The week's own clock: 1 run a night at the run time, every night of the calendar (the default). hourly: Every hour on the hour: 24 runs a night. weekly: Once a week on the week's clock, on the weekday of the first run. "0 */6 * * *": Any 5-field cron, in quotes: minute, hour, day of month, month, weekday.
- `start_date: <YYYY-MM-DD>`: Optional. Runs whose logical date falls before this day are left out.
- `end_date: <YYYY-MM-DD>`: Optional. Runs whose logical date falls after this day are left out.
- `catchup: true  (true | false)`: Whether the schedule is run over the whole calendar. true: Every run the calendar holds, oldest first (the default). false: The schedule's last instant only, as Airflow starts a DAG with no backfill.
- `default_args: {<setting>: <value>}  (materialized | incremental_strategy | trigger_rule | depends_on_past | timeout | retries | retry_delay | soft_fail)`: A task setting every task takes unless its own entry says otherwise.
- `tasks:`: 1 entry per file, by the file's name. A file with no entry takes every default.
- `materialized: table  (table | incremental | snapshot | view | test | sensor)`: How the table is built and kept across the runs, the dbt way. table: Rebuilt from its SELECT on every run, beside the old table, then swapped; a SELECT that fails leaves the old one (the default). incremental: Built on the first run; on every run after, the SELECT's rows are folded in by incremental_strategy. {% if is_incremental() %} ... {% endif %} is kept from the second run on, and {{ this }} is the table itself. snapshot: Every version of each unique_key, kept across the runs with dbt_valid_from and dbt_valid_to (NULL while current); strategy says what opens a new version. view: Not stored: a task that reads it runs its SELECT. test: Builds no table; fails the run its SELECT returns a row. sensor: Waits for data: its SELECT must return a row, and until it does the sensor pokes forward through the landing's later arrivals, up to its timeout. What follows it in that run reads the raw tables as of the instant it succeeded, so a batch that landed late is waited for.
- `depends_on: [<raw table>, <task>]`: The DAG's edges: the raw tables and tasks this one runs after. A file may read only what it depends on; a dependency it does not read (a test, a sensor) is an edge all the same.
- `incremental_strategy: merge  (append | merge | delete+insert | insert_overwrite)`: Incremental only: how a run's rows are folded into the table. append: Adds them (the default without a unique_key). merge: First removes the rows whose unique_key the new rows carry (the default with one). delete+insert: The same as merge. insert_overwrite: First removes every row whose partition_by value the new rows carry.
- `unique_key: [<column>]`: The column, or list of columns, an incremental task replaces old rows by and a snapshot tracks versions by.
- `partition_by: [<column>]`: insert_overwrite only: the column, or list, a run's rows replace a whole partition of.
- `strategy: check  (timestamp | check)`: Snapshot only: what opens a new version of a row. timestamp: A row whose updated_at moved past the current version's. check: A row whose check_cols differ from the current version's.
- `updated_at: <column>`: Snapshot, strategy timestamp: the column that moves on a change.
- `check_cols: [<column>]  ([<column>, ...] | all)`: Snapshot, strategy check: the columns compared. [<column>, ...]: These columns. all: Every column.
- `invalidate_hard_deletes: true`: Snapshot only: a row the SELECT stops returning has its current version closed.
- `trigger_rule: all_success  (all_success | all_failed | all_done | one_success | one_failed | none_failed | none_failed_min_one_success | none_skipped | always)`: Airflow's rule for when the task runs, read off the states of the tasks it follows. Whatever the rule, a task that does not run leaves its table standing. all_success: Every task it follows succeeded; a failure makes it upstream_failed, a skip makes it skipped (the default). all_failed: Every task it follows failed. all_done: Every task it follows finished, whatever happened; it reads the tables as they stand. one_success: At least 1 succeeded. one_failed: At least 1 failed. none_failed: None failed; skipped ones are fine. none_failed_min_one_success: None failed and at least 1 succeeded. none_skipped: None was skipped. always: Runs on every run.
- `depends_on_past: true`: The task runs only if its own last run succeeded; otherwise it is skipped this run.
- `schedule: weekly`: A task's own schedule, the same words and crons as the DAG's: due only on the runs its cron names, skipped on the rest.
- `timeout: 4h`: A task's own wall budget on each run (30s, 15m, 4h, 2d). Past it the task fails that run; a sensor stops waiting.
- `retries: 2`: How many times a failed instance is run again, retry_delay apart, with the raw tables as the landing held them at the retry's instant, so a retry can see a batch the first try missed. What follows it reads as of the try that succeeded.
- `retry_delay: 1h`: How long after a failure the next try waits (30s, 15m, 4h, 2d).
- `soft_fail: true`: Sensor only: one that times out is skipped, not failed.
- `tests: [unique: <column>]  (unique: <column> | not_null: <column> | accepted_values: {column: <column>, values: [a, b]} | relationships: {column: <column>, to: <task>, field: <column>} | severity: warn)`: Run after the build, against the table. A test that finds rows fails the task. unique: <column>: No value twice. not_null: <column>: No NULL. accepted_values: {column: <column>, values: [a, b]}: Nothing outside the list. relationships: {column: <column>, to: <task>, field: <column>}: Every value exists in another task's column. severity: warn: On any test: a hit is reported and the task succeeds.
- `-- task: <name>`: A file: its name is its table's name, and under the header is 1 SELECT (or WITH), built into that table the way its entry says. Plain SQL: window functions, CTEs, JSON functions, date functions, and anything you build from them.
- `SELECT ... '{{ ds }}'  ({{ ds }} | {{ prev_ds }} | {{ ts }} | {{ data_interval_start }} | {{ data_interval_end }} | {{ this }} | {% if is_incremental() %} ... {% endif %})`: Values a run renders bare into the SQL, Airflow's way; quote them. {{ ds }}: The run's logical date: the day its data interval starts, YYYY-MM-DD. {{ prev_ds }}: The run before's logical date. {{ ts }}: The run's own instant. {{ data_interval_start }}: Where the run's data interval starts. {{ data_interval_end }}: Where it ends: the run's instant. {{ this }}: The task's own table from the run before (incremental and snapshot only). {% if is_incremental() %} ... {% endif %}: Kept from the second run on, dropped on the first.

## How you're scored
- +1 the right value. A right null counts.
-  0 null where the source held a value. Silence is free.
- -1 a wrong value. Silent corruption costs.
- -2 a row that should not exist: no matching key, or a second row for the same key. The last row for a key is the one scored.
Score = points over points possible, 4 decimals. Types are strict: TEXT where an INTEGER belongs is wrong.

## Accuracy, then efficiency
Your score is accuracy on the target table after the last run. When 2 DAGs have the same score, the one whose runs do less work per raw row over the whole schedule ranks higher. Being fast never beats being right. No task or size limit.

## Starter
The starter copies both raw tables and reads the log for its target. It runs on the sample and re-adds every file on the full tables.
```sql
/* dag.yml
dag: the_auction
schedule: nightly           # 08:00 UTC
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  ad_events_history:
    materialized: incremental
    depends_on: [ad_events]
  accounts_history:
    materialized: incremental
    depends_on: [accounts]
  ad_impressions:
    materialized: table
    depends_on: [ad_events_history, accounts_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: ad_events_history
SELECT * FROM ad_events;

-- task: accounts_history
SELECT * FROM accounts;

-- task: ad_impressions
SELECT impression_id,
       customer_id,
       event_time AS served_at,
       event_time AS served_date,
       detail AS slot,
       0 AS clicked,
       0 AS billed_micros
FROM ad_events_history;   -- 1 row per key: a second row for the same key costs 2
```

A shape to grow it into:
```sql
/* dag.yml
tasks:
  orders_history:
    materialized: incremental        # grows every run; the landing forgets, this does not
    depends_on: [raw_orders]
  orders_latest:
    depends_on: [orders_history]
    tests:
      - unique: order_id             # a night that breaks this stops what depends on it
  orders:
    depends_on: [orders_latest]      # the edges: what each file runs after
*/

-- task: orders_history
SELECT * FROM raw_orders
{% if is_incremental() %}
WHERE _loaded_at > (SELECT max(_loaded_at) FROM {{ this }})   -- only what landed since the last run
{% endif %}
;

-- task: orders_latest
SELECT *
FROM (
  SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY ...) AS rn
  FROM orders_history
)
WHERE rn = 1                            -- 1 row per key, before any join
;

-- task: orders
SELECT o.order_id, ...
FROM orders_latest AS o
LEFT JOIN ... ON ...                    -- 1 row per key: a second row for the same key costs 2
```

## How the scheduler runs it: running it
- Run on the sample schedules your DAG over the sample rows, every night of the calendar, and checks every cell of the target table after the last run against the rows it should hold. The grid shows each night's run and what each task did in it. The sample does not show every way the full tables are messy. As often as you like.
- Submit stores your DAG for the freeze and schedules a short sanity check on a larger practice set. Your last submission before the code freeze is scheduled over the full tables.
- Submit as often as you like; the last one counts.

Drops Mon 02 Nov 16:00 UTC · freezes Sun 08 Nov 16:00 UTC · results post at the freeze · next drop Mon 09 Nov 16:00 UTC. Submit as often as you like; the last one counts.

## How it works
### 1 challenge a week, scored blind
Every week a new data engineering problem drops with a brief, a small sample, a starter and a freeze. This week is a batch job: a production database is copied into raw tables night after night, and you build 1 clean table from them with a scheduled DAG of SQL. You write it against the sample; your last submission before the freeze is scheduled over the full hidden tables, and every cell of your table after the last run is scored.

### What you are given
The brief: the raw tables as the source team describes them and how many nights of each are kept, the table downstream will load, a few real rows of each raw table with the target rows they should produce, the calendar the loads landed on, and a starter. The sample is honest and small; the full tables hold whatever years of production and nightly loads put there.

### What you write
A DAG: dag.yml and 1 SQL file per table. A file's name is its table's name, and each file is 1 SELECT. dag.yml wires the files (what each depends on) and says how each table is kept; a file may read only what it depends on. 1 file carries the target table's name, and that table is what is scored. Every setting is below, with what it means to a run.

### How the scheduler runs it
The way Airflow and dbt would, over the calendar of the nightly loads: every instant your schedule names is a run (nightly by default, or hourly, weekly, any cron), a run sees each raw table as it stood at that instant, and each table is built as its entry says: rebuilt, grown by a key, kept as a snapshot, a view, a test, or a sensor that waits for data to land. A task that fails leaves its table as the run before left it and stops what depends on it unless its trigger rule says otherwise; the next run happens regardless. The whole calendar runs in seconds, and the target after the last run is scored.

### Start from the starter
The starter is the brief's picture as a DAG that runs: 1 history per raw table, kept across the runs, and the target reading the first. It copies rows and settles nothing, so it holds what the last run could see and scores nothing. Grow it in this order.

### Run on the sample, then submit
Both buttons are yours as often as you like. A sample run also brings a code structure advisory: it reads your DAG for the patterns that fail a run or bend a table at scale, which the sample cannot show.

### The freeze and the run
At the freeze, submissions close. Each member's last one is scheduled over the full raw tables in a sandbox, every run in order, under 1 runtime cap and 1 memory budget for the whole schedule. A target no run built has nothing to score.

### The reveal
On reveal day you get your score and rank, every class of damage the tables and the nights held, and which ones beat you. The board and the week's thread open for approaches and write-ups. The next week has already dropped.

### Bring your own tools
Copy challenge puts the whole brief on your clipboard as plain text. Work by MCP gives an agent the same brief, the sample run, the check, the submit as tools, on your own endpoint.

## What a week is worth
- Profile badges: Gold, silver and bronze: ranks 1, 2 and 3 of the week, kept on your profile.
- Point awards: Every scored finish moves you on the global ladder: 200 for the win, 150 and 120 for the rest of the podium, then by percentile band down to 20 for a run that scored.
- First in: The first clean submission of the week is named on the week, and stays there.
- Weeks in a row: 5, 10, 20 and 52 weeks scored back to back, each kept on your profile.
Awarded once, at the reveal, by your final rank. Submitting earns nothing on its own.

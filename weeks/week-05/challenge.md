# The Close

You're a data engineer at a card payments company. Every night, a job copies the day's changes from its database into 3 raw tables, which keep only recent copies. Finance is closing its books through 2026-10-12 and needs 1 clean row per payment. Write the DAG that builds that table from 2026-09-18 to 2026-10-17: it runs on the schedule you set, and each run sees only what the raw tables hold then.

3 services write to the database, each in its own format and on its own clock, and each records only what it knows. Columns changed meaning, and old rows were never updated. Support fixes stuck payments in the database. A night that fails, or a day with wrong figures, is sent again days later. A copy can still be running when a run starts, or arrive empty. Each export tool writes NULL its own way.

## Raw tables
3 raw tables, landed by a nightly copy job. Each column carries the type the payments team documented for it.

### raw_payments
- Copied nightly: every payment that changed that day.
- The landing keeps the last 7 nights.
- 281,166 rows in the full table.
  payment_id     TEXT   pay_ and 8 characters
  merchant_id    TEXT   M and 6 digits
  amount         TEXT   minor units of the currency
  currency       TEXT   ISO 4217
  status         TEXT   authorized, captured, failed, voided, disputed
  settled        TEXT   minor units paid out that night
  created_at     TEXT   UTC
  captured_at    TEXT   UTC, NULL until captured
  updated_at     TEXT   UTC, set by the app on every change
  metadata       TEXT   JSON
  _batch_id      TEXT   the day the batch copied
  _correction_for TEXT   the day this row restates
  _loaded_at     TEXT   when the batch was loaded

Sample rows of the raw tables: raw_payments, 11 rows, each a JSON array in column order
["payment_id", "merchant_id", "amount", "currency", "status", "settled", "created_at", "captured_at", "updated_at", "metadata", "_batch_id", "_correction_for", "_loaded_at"]
["pay_ps8ppu1l", "M050484", "3463", "JPY", "captured", "1522", "2026-09-20 17:29:33+00", "2026-09-20 19:33:07+00", "2026-09-20 19:33:07+00", "{\"channel\": \"web\", \"attempt\": 1, \"order_ref\": \"ORD-9385051\"}", "2026-09-20", null, "2026-09-21 02:13:50+00"]
["pay_xb7l91vy", "M095042", "17507", "USD", "authorized", "0", "2026-09-20 12:13:27+00", null, "2026-09-20 12:13:27+00", "{\"channel\": \"web\", \"attempt\": 1, \"order_ref\": \"ORD-3237835\"}", "2026-09-20", null, "2026-09-21 02:15:24+00"]
["pay_53oh8afo", "M034646", "12611", "EUR", "Captured", "5355", "2026-09-22 11:37:07+00", "2026-09-22 16:28:13+00", "2026-09-22 16:28:13+00", "{\"channel\": \"web\", \"attempt\": 1}", "2026-09-22", null, "2026-09-23 02:10:12+00"]
["pay_ps8ppu1l", "M050484", "3463", "JPY", "captured", "1941", "2026-09-20 17:29:33+00", "2026-09-20 19:33:07+00", "2026-09-20 19:33:07+00", "{\"channel\": \"web\", \"attempt\": 1, \"order_ref\": \"ORD-9385051\"}", "2026-09-22", null, "2026-09-23 02:13:38+00"]
["pay_6rvwidtt", "M050484", "2936", "JPY", "captured", "1228", "2026-09-23 05:58:43+00", "2026-09-23 09:40:21+00", "2026-09-23 09:40:21+00", "{\"channel\": \"web\", \"attempt\": 2, \"order_ref\": \"ORD-6115410\"}", "2026-09-23", null, "2026-09-24 02:13:42+00"]
["pay_qm0o4man", "M034646", "31443", "EUR", "captured", "31443", "2026-09-24 18:44:19+00", "2026-09-24 20:22:45+00", "2026-09-24 20:22:45+00", "{\"channel\": \"pos\", \"attempt\": 1, \"order_ref\": \"ORD-2834038\"}", "2026-09-24", null, "2026-09-25 02:13:59+00"]
["pay_53oh8afo", "M034646", "12611", "EUR", "Captured", "7256", "2026-09-22 11:37:07+00", "2026-09-22 16:28:13+00", "2026-09-22 16:28:13+00", "{\"channel\": \"web\", \"attempt\": 1}", "2026-09-24", null, "2026-09-25 02:32:13+00"]
["pay_6rvwidtt", "M050484", "2936", "JPY", "captured", "1708", "2026-09-23 05:58:43+00", "2026-09-23 09:40:21+00", "2026-09-23 09:40:21+00", "{\"channel\": \"web\", \"attempt\": 2, \"order_ref\": \"ORD-6115410\"}", "2026-09-24", null, "2026-09-25 02:33:57+00"]
["pay_0h2ld1wn", "M095042", "70550", "USD", "captured", "70550", "2026-09-26 12:59:06+00", "2026-09-26 16:39:21+00", "2026-09-26 16:39:21+00", "{\"channel\": \"pos\", \"attempt\": 1, \"order_ref\": \"ORD-6286975\"}", "2026-09-26", null, "2026-09-27 06:07:17+00"]
["pay_1dacjdn3", "M095042", "2265", "USD", "authorized", "0", "2026-09-27 00:02:59+00", "\\N", "2026-09-27 00:02:59+00", "{\"channel\": \"web\", \"attempt\": 2, \"order_ref\": \"ORD-9874699\"}", "2026-09-27", null, "2026-09-28 02:13:51+00"]
["pay_1b3qdzdw", "M095042", "4554", "USD", "captured", "4554", "2026-09-27 09:36:29+00", "2026-09-27 13:14:22+00", "2026-09-27 13:14:22+00", "{\"channel\": \"app\", \"attempt\": 3, \"order_ref\": \"ORD-1526262\"}", "2026-09-27", null, "2026-09-28 02:27:53+00"]
Landed on: 2026-09-20, 2026-09-20, 2026-09-22, 2026-09-22, 2026-09-23, 2026-09-24, 2026-09-24, 2026-09-24, 2026-09-27, 2026-09-27, 2026-09-27


### raw_fx_rates
- 1 row per currency per business day, published that night.
- The landing keeps the last 2 nights.
- 350 rows in the full table.
  rate_date      TEXT   the day the rate is for
  currency       TEXT   ISO 4217
  usd_rate       TEXT   USD for 1 unit of the currency
  _batch_id      TEXT
  _loaded_at     TEXT

Sample rows of the raw tables: raw_fx_rates, 14 rows, each a JSON array in column order
["rate_date", "currency", "usd_rate", "_batch_id", "_loaded_at"]
["2026-09-17", "EUR", "1.0863", "2026-09-18", "2026-09-19 02:29:21+00"]
["2026-09-17", "JPY", "0.006750", "2026-09-18", "2026-09-19 02:19:12+00"]
["2026-09-18", "EUR", "1.0859", "2026-09-18", "2026-09-19 02:17:38+00"]
["2026-09-18", "JPY", "0.006749", "2026-09-18", "2026-09-19 02:34:55+00"]
["2026-09-21", "EUR", "1.0847", "2026-09-21", "2026-09-22 02:22:03+00"]
["2026-09-21", "JPY", "0.006730", "2026-09-21", "2026-09-22 02:21:44+00"]
["2026-09-22", "EUR", "1.0804", "2026-09-22", "2026-09-23 02:04:55+00"]
["2026-09-22", "JPY", "0.006756", "2026-09-22", "2026-09-23 02:40:55+00"]
["2026-09-23", "EUR", "1.0804", "2026-09-23", "2026-09-24 02:34:06+00"]
["2026-09-23", "JPY", "0.006759", "2026-09-23", "2026-09-24 02:05:26+00"]
["2026-09-24", "EUR", "1.0828", "2026-09-24", "2026-09-25 02:26:46+00"]
["2026-09-24", "JPY", "0.006743", "2026-09-24", "2026-09-25 02:25:22+00"]
["2026-09-25", "EUR", "1.0826", "2026-09-25", "2026-09-26 02:17:23+00"]
["2026-09-25", "JPY", "0.006736", "2026-09-25", "2026-09-26 02:17:18+00"]
Landed on: 2026-09-18, 2026-09-18, 2026-09-18, 2026-09-18, 2026-09-21, 2026-09-21, 2026-09-22, 2026-09-22, 2026-09-23, 2026-09-23, 2026-09-24, 2026-09-24, 2026-09-25, 2026-09-25


### raw_merchants
- The whole merchants table, copied every night.
- The landing holds the latest copy only.
- 18,487 rows in the full table.
  merchant_id    TEXT   M and 6 digits
  name           TEXT
  country        TEXT   ISO 3166, 2 letters
  is_test        TEXT   t or f
  _batch_id      TEXT
  _loaded_at     TEXT

Sample rows of the raw tables: raw_merchants, 24 rows, each a JSON array in column order
["merchant_id", "name", "country", "is_test", "_batch_id", "_loaded_at"]
["M034646", "Merchant 034646", "de", "f", "2026-09-20", "2026-09-21 02:07:24+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-20", "2026-09-21 02:06:27+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-20", "2026-09-21 02:20:18+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-21", "2026-09-22 02:30:46+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-21", "2026-09-22 02:37:21+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-21", "2026-09-22 02:07:33+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-22", "2026-09-23 02:04:41+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-22", "2026-09-23 02:10:52+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-22", "2026-09-23 02:30:48+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-23", "2026-09-24 02:22:09+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-23", "2026-09-24 02:17:31+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-23", "2026-09-24 02:32:56+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-24", "2026-09-25 02:07:35+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-24", "2026-09-25 02:29:49+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-24", "2026-09-25 02:32:48+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-25", "2026-09-26 02:19:31+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-25", "2026-09-26 02:20:06+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-25", "2026-09-26 02:24:36+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-26", "2026-09-27 04:26:36+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-26", "2026-09-27 04:27:48+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-26", "2026-09-27 04:31:48+00"]
["M034646", "Merchant 034646", "de", "f", "2026-09-27", "2026-09-28 02:30:51+00"]
["M050484", "Merchant 050484", "JP", "f", "2026-09-27", "2026-09-28 02:24:29+00"]
["M095042", "Merchant 095042", "US", "f", "2026-09-27", "2026-09-28 02:10:11+00"]
Landed on: 2026-09-20, 2026-09-20, 2026-09-20, 2026-09-21, 2026-09-21, 2026-09-21, 2026-09-22, 2026-09-22, 2026-09-22, 2026-09-23, 2026-09-23, 2026-09-23, 2026-09-24, 2026-09-24, 2026-09-24, 2026-09-25, 2026-09-25, 2026-09-25, 2026-09-27, 2026-09-27, 2026-09-27, 2026-09-27, 2026-09-27, 2026-09-27


## Target table: fct_payments
The target table has exactly these columns.
  payment_id     text, KEY, not null   TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  status         enum, nullable   The payment's last state in the source. 2 processors write this column, each in its own words. One of: authorized, captured, failed, voided, disputed. Anything else is null. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  amount_usd     numeric, nullable   USD at the rate of the day it was created, in UTC. Minor units follow ISO 4217: JPY has 0, KWD has 3. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  settled_usd    numeric, not null   Everything paid out for it, USD at the same rate. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  settled_in_period_usd numeric, not null   Of that, what belongs to the days being closed. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  captured_at    timestamp, nullable   When it was captured; null if it never was. A time with no zone is UTC. TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  order_ref      text, nullable   The order_ref of metadata, as last known, as text. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  merchant_country text, nullable   The merchant's country on the day it was created, upper case. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
- The table finance receives: 1 row per key, these columns, nothing else.
- Every cell is scored against the truth, after the last run. The rows under the sheet are what the sample rows must produce.

## Notes from finance
- Test merchants are not business: their payments stay out.
- A day with no rate uses the latest earlier rate.
- A rate landed again replaces the one before it.
- The landing column for metadata is 40 characters wide.

## The rows of the target table those sample rows should produce
{"status": "captured", "order_ref": "ORD-9385051", "amount_usd": "23.37", "payment_id": "pay_ps8ppu1l", "captured_at": "2026-09-20T19:33:07Z", "settled_usd": "23.37", "merchant_country": "JP", "settled_in_period_usd": "23.37"}
{"status": "authorized", "order_ref": "ORD-3237835", "amount_usd": "175.07", "payment_id": "pay_xb7l91vy", "captured_at": null, "settled_usd": "0.00", "merchant_country": "US", "settled_in_period_usd": "0.00"}
{"status": "captured", "order_ref": null, "amount_usd": "136.25", "payment_id": "pay_53oh8afo", "captured_at": "2026-09-22T16:28:13Z", "settled_usd": "136.25", "merchant_country": "DE", "settled_in_period_usd": "136.25"}
{"status": "captured", "order_ref": "ORD-6115410", "amount_usd": "19.84", "payment_id": "pay_6rvwidtt", "captured_at": "2026-09-23T09:40:21Z", "settled_usd": "19.84", "merchant_country": "JP", "settled_in_period_usd": "19.84"}
{"status": "captured", "order_ref": "ORD-2834038", "amount_usd": "340.46", "payment_id": "pay_qm0o4man", "captured_at": "2026-09-24T20:22:45Z", "settled_usd": "340.46", "merchant_country": "DE", "settled_in_period_usd": "340.46"}
{"status": "captured", "order_ref": "ORD-6286975", "amount_usd": "705.50", "payment_id": "pay_0h2ld1wn", "captured_at": "2026-09-26T16:39:21Z", "settled_usd": "705.50", "merchant_country": "US", "settled_in_period_usd": "705.50"}
{"status": "authorized", "order_ref": "ORD-9874699", "amount_usd": "22.65", "payment_id": "pay_1dacjdn3", "captured_at": null, "settled_usd": "0.00", "merchant_country": "US", "settled_in_period_usd": "0.00"}
{"status": "captured", "order_ref": "ORD-1526262", "amount_usd": "45.54", "payment_id": "pay_1b3qdzdw", "captured_at": "2026-09-27T13:14:22Z", "settled_usd": "45.54", "merchant_country": "US", "settled_in_period_usd": "45.54"}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  fct_payments:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: fct_payments
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 03:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM fct_payments   # after the last run, every cell scored

- About 300,000 raw rows across 3 raw tables, landed night by night
- 30 nights of landings; schedule: nightly runs the DAG 30 times, once a night at 03:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: raw_payments keeps the last 7 nights; raw_fx_rates keeps the last 2 nights; raw_merchants holds the latest night's copy only
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Window functions, CTEs, JSON functions, date functions are built in
- No function is added and none can be: what you write runs as written
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
30 nights, 2026-09-18 to 2026-10-17 (the window 2026-09-18 03:00:00 to 2026-10-18 03:00:00 UTC); `schedule: nightly` runs the DAG 30 times, once a night at 03:00 UTC (cron 0 3 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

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
- `-- task: <name>`: A file: its name is its table's name, and under the header is 1 SELECT (or WITH, or VALUES), built into that table the way its entry says. Plain SQL: window functions, CTEs, JSON functions, date functions, and anything you build from them.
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
The starter keeps each raw table and builds the target from 1. It runs on the sample; the full tables will show what it re-adds.
```sql
/* dag.yml
dag: the_close
schedule: nightly
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  payments_history:
    materialized: incremental
    depends_on: [raw_payments]
  fx_rates_history:
    materialized: incremental
    depends_on: [raw_fx_rates]
  merchants_history:
    materialized: incremental
    depends_on: [raw_merchants]
  fct_payments:
    materialized: table
    depends_on: [payments_history, fx_rates_history, merchants_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: payments_history
SELECT * FROM raw_payments;

-- task: fx_rates_history
SELECT * FROM raw_fx_rates;

-- task: merchants_history
SELECT * FROM raw_merchants;

-- task: fct_payments
SELECT payment_id,
       status,
       amount AS amount_usd,
       settled AS settled_usd,
       settled AS settled_in_period_usd,
       captured_at,
       json_extract(metadata, '$.order_ref') AS order_ref,
       NULL AS merchant_country
FROM payments_history;   -- 1 row per key: a second row for the same key costs 2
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

Drops Mon 12 Oct 16:00 UTC · freezes Sun 18 Oct 16:00 UTC · results post at the freeze · next drop Mon 19 Oct 16:00 UTC. Submit as often as you like; the last one counts.

## How it works
### 1 challenge a week, scored blind
Every week a new data engineering problem drops with a brief, a small sample, a starter and a freeze. This week is a batch job: a production database is copied into raw tables night after night, and you build 1 clean table from them with a scheduled DAG of SQL. You write it against the sample; your last submission before the freeze is scheduled over the full hidden tables, and every cell of your table after the last run is scored.

### What you are given
The brief: the raw tables as the source team describes them and how the landing keeps each, the table downstream will load, a few real rows of each raw table with the target rows they should produce, the calendar the loads landed on, and a starter. The sample is honest and small; the full tables hold whatever years of production and nightly loads put there.

### What you write
A DAG: dag.yml and 1 SQL file per table. A file's name is its table's name, and each file is 1 SELECT. dag.yml wires the files (what each depends on) and says how each table is kept; a file may read only what it depends on. 1 file carries the target table's name, and that table is what is scored. Every setting is below, with what it means to a run.

### How the scheduler runs it
The way Airflow and dbt would, over the landing's calendar: every instant your schedule names is a run (nightly by default, or hourly, weekly, any cron), a run sees each raw table as the landing held it at that instant, and each table is built as its entry says: rebuilt, grown by a key, kept as a snapshot, a view, a test, or a sensor that waits for data to land. A task that fails leaves its table as the run before left it and stops what depends on it unless its trigger rule says otherwise; the next run happens regardless. The whole calendar runs in seconds, and the target after the last run is scored.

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

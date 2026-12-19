# The Timecard

You're a data engineer at a company that runs warehouses. Hourly staff swipe a badge at a time clock when they start work, when they stop, and around their meal break. Payroll needs 1 clean row per employee per week: the days and hours worked, the overtime, the punches still waiting for a partner, and the hourly rate. The time clocks provide punches, a log with a row for every swipe. The timekeeping app provides timecard_edits, a log with a row each time a manager adds a punch someone forgot or deletes one made by mistake. The HR system provides staff, a nightly snapshot of everyone on the payroll with their badge and pay rate. Write the DAG that builds payroll's table for the 4 weeks from 2026-11-15 to 2026-12-12.

The clocks are 3 models bought over 10 years, each with its own buttons and formats. A clock that loses its network sends its punches when it is back. People forget to punch or press the wrong button, and a manager fixes it days later. HR hands a returned badge out again. Raises are keyed in before or after the day they start. The copy job was patched under pressure more than once.

## Raw tables
3 raw tables, landed by a nightly copy job. Each column carries the type the workforce systems team documented for it.

### punches
- A log: a row for every swipe of a badge at a time clock.
- 1 file per day, copied the next morning.
- Only the last 3 nights are kept.
- 36,657 rows in the full table.
  punch_id       TEXT   the clock's id for the swipe
  clock_id       TEXT   the clock, like C-014
  badge          TEXT   the badge that was swiped, as the clock's reader gives it
  direction      TEXT   IN or OUT; the newest clocks also log MEAL and BREAK punches
  punched_at     TEXT   when the badge was swiped, UTC
  _batch_id      TEXT   the day of the punches in the file
  _loaded_at     TEXT   when the copy job loaded the file, UTC

Sample rows of the raw tables: punches, 17 rows, each a JSON array in column order
["punch_id", "clock_id", "badge", "direction", "punched_at", "_batch_id", "_loaded_at"]
["p326cfc6a8e", "C-004", "219372", "IN", "2026-11-15 22:09", "2026-11-15", "2026-11-16 10:02:33+00"]
["pad44afc747", "C-002", "118551", "IN", "11/16/2026 06:59 AM", "2026-11-16", "2026-11-17 04:39:41+00"]
["p1c419a3ca2", "C-002", "118551", "OUT", "11/16/2026 10:41 AM", "2026-11-16", "2026-11-17 04:39:41+00"]
["p87e053554c", "C-002", "118551", "IN", "11/16/2026 11:44 AM", "2026-11-16", "2026-11-17 04:39:41+00"]
["p86ca3a34ee", "C-004", "219372", "OUT", "2026-11-16 06:05", "2026-11-16", "2026-11-17 04:39:41+00"]
["p22ebdf7363", "C-004", "219372", "IN", "2026-11-16 22:08", "2026-11-16", "2026-11-17 04:39:41+00"]
["p7fb554d61a", "C-005", "228974", "IN", "2026-11-16 08:24", "2026-11-16", "2026-11-17 04:39:41+00"]
["pa7cb72c479", "C-005", "228974", "OUT", "2026-11-16 16:51", "2026-11-16", "2026-11-17 04:39:41+00"]
["p07d9427dbd", "C-013", "569845", "IN", "2026-11-16 08:39", "2026-11-16", "2026-11-17 04:39:41+00"]
["pbf58a417b5", "C-013", "569845", "OUT", "2026-11-16 14:19", "2026-11-16", "2026-11-17 04:39:41+00"]
["p2d517fe64d", "C-025", "137557", "IN", "2026-11-16 09:02", "2026-11-16", "2026-11-17 04:39:41+00"]
["p4c118b779c", "C-025", "118353", "IN", "2026-11-16 09:39", "2026-11-16", "2026-11-17 04:39:41+00"]
["p58f5dc5583", "C-025", "118353", "OUT", "2026-11-16 14:37", "2026-11-16", "2026-11-17 04:39:41+00"]
["pd49b047814", "C-025", "137557", "OUT", "2026-11-16 17:57", "2026-11-16", "2026-11-17 04:39:41+00"]
["pc4286a20ae", "C-026", "185567", "IN", "2026-11-16 08:23", "2026-11-16", "2026-11-17 04:39:41+00"]
["p02fe03a7b0", "C-026", "185567", "OUT", "2026-11-16 13:44", "2026-11-16", "2026-11-17 04:39:41+00"]
["p9cf654eda4", "C-026", "185567", "OUT", "2026-11-16 13:44", "2026-11-16", "2026-11-17 04:39:41+00"]
Landed on: 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16


### timecard_edits
- A log: a row each time a manager adds or deletes a punch on a timecard.
- 1 file per day, copied the next morning.
- Only the last 3 nights are kept.
- 960 rows in the full table.
  edit_id        TEXT   the app's id for the edit
  employee_id    TEXT   whose timecard was edited
  action         TEXT   add or delete
  direction      TEXT   IN or OUT
  punch_time     TEXT   the time of the punch added or deleted, UTC
  entered_at     TEXT   when the manager made the edit, UTC
  _batch_id      TEXT   the day of the edits in the file
  _loaded_at     TEXT   when the copy job loaded the file, UTC

Sample rows of the raw tables: timecard_edits, 1 rows, each a JSON array in column order
["edit_id", "employee_id", "action", "direction", "punch_time", "entered_at", "_batch_id", "_loaded_at"]
["e140e403db0", "E315595", "add", "OUT", "2026-11-16 15:32", "2026-11-17 17:04:50", "2026-11-17", "2026-11-18 05:19:27+00"]
Landed on: 2026-11-17


### staff
- A nightly snapshot of everyone on the payroll.
- Only the latest copy is kept.
- 12,400 rows in the full table.
  employee_id    TEXT   HR's id for the person: E and 6 digits
  badge          TEXT   the number of the badge they hold
  pay_type       TEXT   hourly or salaried
  hourly_rate    TEXT   dollars an hour; empty for salaried staff
  rate_from      TEXT   the date the rate takes effect
  _loaded_at     TEXT   when the snapshot was taken, UTC

Sample rows of the raw tables: staff, 28 rows, each a JSON array in column order
["employee_id", "badge", "pay_type", "hourly_rate", "rate_from", "_loaded_at"]
["E115233", "118353", "hourly", "19.75", "2026-03-08", "2026-11-15 03:44:32+00"]
["E146909", "137557", "hourly", "23.50", "2026-02-08", "2026-11-15 03:44:32+00"]
["E159981", "569845", "hourly", "20.50", "2026-05-10", "2026-11-15 03:44:32+00"]
["E226099", "185567", "hourly", "28.00", "2026-09-06", "2026-11-15 03:44:32+00"]
["E315595", "118551", "hourly", "28.00", "2026-08-23", "2026-11-15 03:44:32+00"]
["E481894", "219372", "hourly", "20.50", "2026-03-22", "2026-11-15 03:44:32+00"]
["E497732", "228974", "salaried", null, "2025-09-21", "2026-11-15 03:44:32+00"]
["E115233", "118353", "hourly", "19.75", "2026-03-08", "2026-11-16 04:09:21+00"]
["E146909", "137557", "hourly", "23.50", "2026-02-08", "2026-11-16 04:09:21+00"]
["E159981", "569845", "hourly", "20.50", "2026-05-10", "2026-11-16 04:09:21+00"]
["E226099", "185567", "hourly", "28.00", "2026-09-06", "2026-11-16 04:09:21+00"]
["E315595", "118551", "hourly", "28.00", "2026-08-23", "2026-11-16 04:09:21+00"]
["E481894", "219372", "hourly", "20.50", "2026-03-22", "2026-11-16 04:09:21+00"]
["E497732", "228974", "salaried", null, "2025-09-21", "2026-11-16 04:09:21+00"]
["E115233", "118353", "hourly", "19.75", "2026-03-08", "2026-11-17 03:30:08+00"]
["E146909", "137557", "hourly", "23.50", "2026-02-08", "2026-11-17 03:30:08+00"]
["E159981", "569845", "hourly", "20.50", "2026-05-10", "2026-11-17 03:30:08+00"]
["E226099", "185567", "hourly", "28.00", "2026-09-06", "2026-11-17 03:30:08+00"]
["E315595", "118551", "hourly", "28.00", "2026-08-23", "2026-11-17 03:30:08+00"]
["E481894", "219372", "hourly", "20.50", "2026-03-22", "2026-11-17 03:30:08+00"]
["E497732", "228974", "salaried", null, "2025-09-21", "2026-11-17 03:30:08+00"]
["E115233", "118353", "hourly", "19.75", "2026-03-08", "2026-11-18 03:34:57+00"]
["E146909", "137557", "hourly", "23.50", "2026-02-08", "2026-11-18 03:34:57+00"]
["E159981", "569845", "hourly", "20.50", "2026-05-10", "2026-11-18 03:34:57+00"]
["E226099", "185567", "hourly", "28.00", "2026-09-06", "2026-11-18 03:34:57+00"]
["E315595", "118551", "hourly", "28.00", "2026-08-23", "2026-11-18 03:34:57+00"]
["E481894", "219372", "hourly", "20.50", "2026-03-22", "2026-11-18 03:34:57+00"]
["E497732", "228974", "salaried", null, "2025-09-21", "2026-11-18 03:34:57+00"]
Landed on: 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-15, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-16, 2026-11-17, 2026-11-17, 2026-11-17, 2026-11-17, 2026-11-17, 2026-11-17, 2026-11-17


## Target table: timecards
The target table has exactly these columns.
  employee_id    text, KEY, not null   Whoever HR showed holding the badge when it was swiped. Only hourly staff have rows; a badge HR never listed is nobody. HR hands a leaver's badge to a later new hire. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  week_start     text, KEY, not null   The Sunday the week starts on, like 2026-11-15. A shift belongs to the day and the week it starts in. An IN over 3 hours after the last OUT starts a new shift. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  days_worked    int, not null   Days on which a shift with paid hours starts. INTEGER, not TEXT. '4' is wrong.
  hours_worked   numeric, not null   Time from each IN to the OUT that closes it, in hours to 2 decimals. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  overtime_hours numeric, not null   Hours worked over 40 in the week; 0 when there are none. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  unpaired_punches int, not null   Punches left with no partner once every correction is in. Each belongs to the week it was punched in. INTEGER, not TEXT. '4' is wrong.
  hourly_rate    numeric, not null   The rate in effect on the week's first day. A rate is in effect from its rate_from date, whenever it was keyed in. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
- This is the table payroll gets: exactly these columns, 1 row per key.
- After the DAG's last run, every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample input should produce.

## Notes from payroll
- An OUT closes the IN right before it; a punch with no partner counts no hours.
- A meal break is unpaid, and a rest break is paid.
- A punch a manager adds counts like a swipe; one a manager deletes never was.
- A week runs Sunday to Saturday, and a day is a UTC day.
- The newest clocks have a button for the meal break and one for the rest break.

## The rows of the target table those sample rows should produce
{"week_start": "2026-11-15", "days_worked": 1, "employee_id": "E115233", "hourly_rate": "19.75", "hours_worked": "4.97", "overtime_hours": "0.00", "unpaired_punches": 0}
{"week_start": "2026-11-15", "days_worked": 1, "employee_id": "E146909", "hourly_rate": "23.50", "hours_worked": "8.92", "overtime_hours": "0.00", "unpaired_punches": 0}
{"week_start": "2026-11-15", "days_worked": 1, "employee_id": "E159981", "hourly_rate": "20.50", "hours_worked": "5.67", "overtime_hours": "0.00", "unpaired_punches": 0}
{"week_start": "2026-11-15", "days_worked": 1, "employee_id": "E226099", "hourly_rate": "28.00", "hours_worked": "5.35", "overtime_hours": "0.00", "unpaired_punches": 0}
{"week_start": "2026-11-15", "days_worked": 1, "employee_id": "E315595", "hourly_rate": "28.00", "hours_worked": "7.50", "overtime_hours": "0.00", "unpaired_punches": 0}
{"week_start": "2026-11-15", "days_worked": 1, "employee_id": "E481894", "hourly_rate": "20.50", "hours_worked": "7.93", "overtime_hours": "0.00", "unpaired_punches": 1}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  timecards:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: timecards
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 06:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM timecards   # after the last run, every cell scored

- About 50,000 raw rows across 3 raw tables, landed night by night
- 28 nights of landings; schedule: nightly runs the DAG 28 times, once a night at 06:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: punches and timecard_edits keep the last 3 nights; staff holds the latest night's copy only
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Write the SQL you know: every dialect the problem pages accept is read here the same way
- Window functions, CTEs, JSON functions, date functions and the functions those dialects share are built in
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
28 nights, 2026-11-15 to 2026-12-12 (the window 2026-11-15 06:00:00 to 2026-12-13 06:00:00 UTC); `schedule: nightly` runs the DAG 28 times, once a night at 06:00 UTC (cron 0 6 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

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
The starter copies each raw table and reads the punches for its target. It runs on the sample and re-adds every row on the full tables.
```sql
/* dag.yml
dag: the_timecard
schedule: nightly           # 06:00 UTC
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  punches_history:
    materialized: incremental
    depends_on: [punches]
  timecard_edits_history:
    materialized: incremental
    depends_on: [timecard_edits]
  staff_history:
    materialized: incremental
    depends_on: [staff]
  timecards:
    materialized: table
    depends_on: [punches_history, timecard_edits_history, staff_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: punches_history
SELECT * FROM punches;

-- task: timecard_edits_history
SELECT * FROM timecard_edits;

-- task: staff_history
SELECT * FROM staff;

-- task: timecards
SELECT badge AS employee_id,
       _batch_id AS week_start,
       1 AS days_worked,
       0 AS hours_worked,
       0 AS overtime_hours,
       0 AS unpaired_punches,
       0 AS hourly_rate
FROM punches_history;   -- 1 row per key: a second row for the same key costs 2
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

Drops Mon 07 Dec 16:00 UTC · freezes Sun 13 Dec 16:00 UTC · results post at the freeze · next drop Mon 14 Dec 16:00 UTC. Submit as often as you like; the last one counts.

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

# The Shot

You're a data engineer at a company that molds plastic parts. A machine closes a mold, fills it with plastic and opens it again: 1 cycle, called a shot, makes 1 part in each hollow of the mold, called a cavity. Planning needs 1 clean row per job, a run of 1 part: its shots, the parts it made, the scrap, when it started and how long it ran. The machine controllers provide shot_counts, a log of each machine's shot counter, read every 2 hours and whenever the job on the machine changes. The quality tablets provide scrap_tickets, a log with a row each time an operator books scrap against a job. The planning system provides jobs, a nightly snapshot of the jobs on the floor. Write the DAG that builds planning's table of the jobs run from 2026-11-06 to 2026-12-05.

Each plant had its own contractor, and some are replacing their data collectors. A controller that loses power starts over, and a busy one does not reply. Operators key a job in late, and the shift lead fixes the log next day. A job set aside for a rush order goes back on where a machine is free. Scrap is counted or weighed, and quality sorts it again later. The copy job was patched in a hurry.

## Raw tables
3 raw tables, landed by a nightly copy job. Each column carries the type the plant systems team documented for it.

### shot_counts
- A log: a row for each machine every 2 hours, and whenever its job changes.
- 1 file per UTC day, copied the next morning.
- Only the last 3 nights are kept.
- 61,909 rows in the full table.
  machine        TEXT   the machine, like M-014
  job            TEXT   the job keyed in at the machine; empty between jobs
  counter        TEXT   the machine's shot counter: 16 bits, back to 0 if the controller restarts
  quality        TEXT   192 when the controller replied to the read
  read_at        TEXT   when the counter was read, UTC
  _batch_id      TEXT   the UTC day of the reads in the file
  _loaded_at     TEXT   when the copy job loaded the file, UTC

Sample rows of the raw tables: shot_counts, 17 rows, each a JSON array in column order
["machine", "job", "counter", "quality", "read_at", "_batch_id", "_loaded_at"]
["M-016", "J855224", "14101", "192", "2026-11-06T23:49:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-031", "J983065", "9138", "192", "2026-11-06T09:18:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-031", "J983065", "10001", "192", "2026-11-06T10:44:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-036", "J920092", "10364", "192", "2026-11-06T08:17:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-036", "J920092", "11892", "192", "2026-11-06T09:36:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-038", "J141643", "1129", "192", "2026-11-06T07:06:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-038", "J141643", "1153", "192", "2026-11-06T07:07:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-038", "J141643", "4542", "192", "2026-11-06T09:05:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-039", "J735568", "2091", "192", "1793946840", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-039", "J735568", "2029", "192", "2026-11-06T06:30:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-039", "J735568", "3955", "192", "2026-11-06T08:27:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-044", null, "14625", "192", "2026-11-06T17:11:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-044", "J807218", "14628", "192", "2026-11-06T17:14:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-044", "J807218", "16393", "192", "2026-11-06T19:01:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-060", "J338747", "11115", "192", "2026-11-06T07:11:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-060", "J338747", "12351", "192", "2026-11-06T08:37:00Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["M-016", "J855224", "14566", "192", "2026-11-07T00:37:00Z", "2026-11-07", "2026-11-08 11:14:51+00"]
Landed on: 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-08


### scrap_tickets
- A log: a row each time an operator books scrap against a job.
- 1 file per UTC day, copied the next morning.
- Only the last 3 nights are kept.
- 9,410 rows in the full table.
  ticket_id      TEXT   the tablet's id for the ticket
  job            TEXT   the job the scrap is booked against
  qty            TEXT   how many parts, or how much weight
  unit           TEXT   pcs, or kg when the scrap was weighed
  booked_at      TEXT   when it was booked, UTC
  _batch_id      TEXT   the UTC day of the tickets in the file
  _loaded_at     TEXT   when the copy job loaded the file, UTC

Sample rows of the raw tables: scrap_tickets, 3 rows, each a JSON array in column order
["ticket_id", "job", "qty", "unit", "booked_at", "_batch_id", "_loaded_at"]
["Tb81d736199", "J141643", "2.201", "kg", "2026-11-06T09:09:36Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["Tb81d736199", "J141643", "2.201", "kg", "2026-11-06T09:09:36Z", "2026-11-06", "2026-11-07 05:03:49+00"]
["T9e106f0382", "J983065", "9.814", "kg", "2026-11-06T11:22:31Z", "2026-11-06", "2026-11-07 05:03:49+00"]
Landed on: 2026-11-06, 2026-11-06, 2026-11-06


### jobs
- A nightly snapshot of the jobs on the floor.
- Only the latest copy is kept.
- 28,683 rows in the full table.
  job            TEXT   the job number: J and 6 digits
  part           TEXT   the part number it makes
  cavities       TEXT   how many cavities of its mold are running
  part_weight_g  TEXT   the weight of 1 part, in grams
  job_type       TEXT   production, or trial for a mold tryout
  _loaded_at     TEXT   when the snapshot was taken, UTC

Sample rows of the raw tables: jobs, 15 rows, each a JSON array in column order
["job", "part", "cavities", "part_weight_g", "job_type", "_loaded_at"]
["J141643", "P-81162", "1", "6.2", "production", "2026-11-06 03:48:57+00"]
["J338747", "P-18730", "32", "0.8", "trial", "2026-11-06 03:48:57+00"]
["J735568", "P-90921", "2", "7.3", "production", "2026-11-06 03:48:57+00"]
["J807218", "P-53357", "8", "0.9", "production", "2026-11-06 03:48:57+00"]
["J855224", "P-84451", "8", "13.8", "production", "2026-11-06 03:48:57+00"]
["J920092", "P-13767", "4", "83.6", "production", "2026-11-06 03:48:57+00"]
["J983065", "P-55174", "4", "66.2", "production", "2026-11-06 03:48:57+00"]
["J141643", "P-81162", "1", "6.2", "production", "2026-11-07 03:51:25+00"]
["J338747", "P-18730", "32", "0.8", "trial", "2026-11-07 03:51:25+00"]
["J735568", "P-90921", "2", "7.3", "production", "2026-11-07 03:51:25+00"]
["J807218", "P-53357", "8", "0.9", "production", "2026-11-07 03:51:25+00"]
["J855224", "P-84451", "8", "13.8", "production", "2026-11-07 03:51:25+00"]
["J920092", "P-13767", "4", "83.6", "production", "2026-11-07 03:51:25+00"]
["J983065", "P-55174", "4", "66.2", "production", "2026-11-07 03:51:25+00"]
["J855224", "P-84451", "8", "13.8", "production", "2026-11-08 04:05:24+00"]
Landed on: 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-06, 2026-11-07


## Target table: job_output
The target table has exactly these columns.
  job            text, KEY, not null   The job number: J and 6 digits. A mold tryout is not production: no row. A job with no read made nothing: no row. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  part           text, nullable   The part number the job makes. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  shots          int, not null   How far the counter ran while the job was on, on every machine it ran on. 2 makes of data collector read the same counter, each its own way. INTEGER, not TEXT. '4' is wrong.
  parts_made     int, not null   Each shot makes 1 part per cavity running when it was made. INTEGER, not TEXT. '4' is wrong.
  scrap_parts    int, not null   Parts booked as scrap; 0 when none were. Weighed scrap is its weight over the part's weight, to a whole part. INTEGER, not TEXT. '4' is wrong.
  started_at     timestamp, not null   The job's first read, in UTC. TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close.
  run_hours      numeric, not null   Hours between the reads that count, to 2 decimals. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
- This is the table planning gets: exactly these columns, 1 row per key.
- After the DAG's last run, every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample input should produce.

## Notes from planning
- Shots and hours count between 2 reads in a row on a machine, both the same job.
- The cavities running at a shot are in the latest jobs snapshot taken before it.
- A read sent again in a later file replaces the read as it was first sent.
- A ticket with a count below 0 takes parts back off the job's scrap.
- The older machine panels have a number pad and no letter keys.

## The rows of the target table those sample rows should produce
{"job": "J735568", "part": "P-90921", "shots": 1926, "run_hours": "1.95", "parts_made": 3852, "started_at": "2026-11-06T06:30:00Z", "scrap_parts": 0}
{"job": "J141643", "part": "P-81162", "shots": 3413, "run_hours": "1.98", "parts_made": 3413, "started_at": "2026-11-06T07:06:00Z", "scrap_parts": 355}
{"job": "J920092", "part": "P-13767", "shots": 1528, "run_hours": "1.32", "parts_made": 6112, "started_at": "2026-11-06T08:17:00Z", "scrap_parts": 0}
{"job": "J983065", "part": "P-55174", "shots": 863, "run_hours": "1.43", "parts_made": 3452, "started_at": "2026-11-06T09:18:00Z", "scrap_parts": 148}
{"job": "J807218", "part": "P-53357", "shots": 1765, "run_hours": "1.78", "parts_made": 14120, "started_at": "2026-11-06T17:14:00Z", "scrap_parts": 0}
{"job": "J855224", "part": "P-84451", "shots": 465, "run_hours": "0.80", "parts_made": 3720, "started_at": "2026-11-06T23:49:00Z", "scrap_parts": 0}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  job_output:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: job_output
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 06:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM job_output   # after the last run, every cell scored

- About 100,000 raw rows across 3 raw tables, landed night by night
- 30 nights of landings; schedule: nightly runs the DAG 30 times, once a night at 06:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: shot_counts and scrap_tickets keep the last 3 nights; jobs holds the latest night's copy only
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Write the SQL you know: every dialect the problem pages accept is read here the same way
- Window functions, CTEs, JSON functions, date functions and the functions those dialects share are built in
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
30 nights, 2026-11-06 to 2026-12-05 (the window 2026-11-06 06:00:00 to 2026-12-06 06:00:00 UTC); `schedule: nightly` runs the DAG 30 times, once a night at 06:00 UTC (cron 0 6 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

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
The starter copies each raw table and reads the shot counts for its target. It runs on the sample and re-adds every row on the full tables.
```sql
/* dag.yml
dag: the_shot
schedule: nightly           # 06:00 UTC
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  shot_counts_history:
    materialized: incremental
    depends_on: [shot_counts]
  scrap_tickets_history:
    materialized: incremental
    depends_on: [scrap_tickets]
  jobs_history:
    materialized: incremental
    depends_on: [jobs]
  job_output:
    materialized: table
    depends_on: [shot_counts_history, scrap_tickets_history, jobs_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: shot_counts_history
SELECT * FROM shot_counts;

-- task: scrap_tickets_history
SELECT * FROM scrap_tickets;

-- task: jobs_history
SELECT * FROM jobs;

-- task: job_output
SELECT job,
       machine AS part,
       counter AS shots,
       counter AS parts_made,
       0 AS scrap_parts,
       read_at AS started_at,
       0 AS run_hours
FROM shot_counts_history;   -- 1 row per key: a second row for the same key costs 2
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

Drops Mon 30 Nov 16:00 UTC · freezes Sun 06 Dec 16:00 UTC · results post at the freeze · next drop Mon 07 Dec 16:00 UTC. Submit as often as you like; the last one counts.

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

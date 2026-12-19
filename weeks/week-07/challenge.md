# The Timetable

You're a data engineer at a city bus and light rail agency. Each bus and train reports its trips as it runs them, and the service planning team needs 1 clean row per trip: when it was due, when it left, and how late it was. Each night, a job copies 2 raw tables out of 2 systems. The realtime ingest provides trip_updates, a log with a row for every start, end or cancellation a vehicle reported, 1 file per day. The planning team's schedule export provides trips, the timetable with every trip's first departure, published whole as a new version about once a week. Write the DAG that builds the planners' trip table for the days from 2026-10-02 to 2026-10-31.

The bus and rail units come from 2 suppliers, each with its own clock and its own words. A unit that loses its link holds its reports and sends them when it reconnects. The export stamps every file with the time its run began, and the rail file is loaded last. A new timetable comes weekly, sometimes days early, sometimes sent again with fixes. A planner opens the file in a spreadsheet first.

## Raw tables
2 raw tables, landed by a nightly copy job. Each column carries the type the ingest team documented for it.

### trip_updates
- A log: 1 row per start, end or cancellation a vehicle reported.
- 1 file per calendar day, cut at midnight on the agency's clock.
- Only the last 5 nights are kept.
- 248,460 rows in the full table.
  update_id      TEXT   the ingest's id for the report
  trip_id        TEXT   the timetable's trip id
  start_date     TEXT   the trip's service day, YYYYMMDD
  route_id       TEXT   the route, when the feed sent one
  vehicle_id     TEXT   the fleet number
  event_type     TEXT   start, end or cancel
  schedule_relationship TEXT   SCHEDULED, ADDED or CANCELED
  event_time     TEXT   the unit's clock, seconds since 1970
  feed           TEXT   bus or rail: the supplier's feed
  _batch_id      TEXT   the calendar day the file covers
  _loaded_at     TEXT   when the export run began, UTC

Sample rows of the raw tables: trip_updates, 16 rows, each a JSON array in column order
["update_id", "trip_id", "start_date", "route_id", "vehicle_id", "event_type", "schedule_relationship", "event_time", "feed", "_batch_id", "_loaded_at"]
["tu2466544897", "1942462", "20261004", null, "2594", "end", "SCHEDULED", "1791123778", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu2466544897", "1942462", "20261004", null, "2594", "end", "SCHEDULED", "1791123778", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu2743567048", "2726443", "20261003", null, "2499", "start", "SCHEDULED", "1791105057", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu3882877296", "1071372", "20261004", null, "2545", "start", "SCHEDULED", "1791171445", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu5398002809", "2726443", "20261003", null, "2499", "end", "SCHEDULED", "1791107460", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu6537313057", "1071372", "20261004", null, "2545", "end", "SCHEDULED", "1791173470", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu7170406416", "2338412", "20261004", "\\N", "1362", "start", "SCHEDULED", "1791167887", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu7306090016", "1784082", "20261004", null, " 2372 ", "start", "SCHEDULED", "1791131100", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu9812109136", "1942462", "20261004", null, "2594", "start", "SCHEDULED", "1791117801", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu9824842177", "2338412", "20261004", "\\N", "1362", "end", "SCHEDULED", "1791173572", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu9960525777", "1784082", "20261004", null, " 2372 ", "end", "SCHEDULED", "1791137006", "bus", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu2081081696", "3130312", "20261004", null, null, "cancel", "CANCELED", "1791148320", "rail", "2026-10-04", "2026-10-05 12:04:54+00"]
["tu2156171305", "1031777", "20261005", null, "1340", "end", "SCHEDULED", "1791228910", "bus", "2026-10-05", "2026-10-06 15:32:11+00"]
["tu9501735544", "1031777", "20261005", null, "1340", "start", "SCHEDULED", "1791224813", "bus", "2026-10-05", "2026-10-06 15:32:11+00"]
["tu4435259632", "4191458", "20261006", null, "1355", "start", "SCHEDULED", "1791354714", "bus", "2026-10-06", "2026-10-07 11:56:44+00"]
["tu7089695393", "4191458", "20261006", null, "1355", "end", "SCHEDULED", "1791357807", "bus", "2026-10-07", "2026-10-08 11:47:08+00"]
Landed on: 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-04, 2026-10-06, 2026-10-06, 2026-10-06, 2026-10-07


### trips
- The timetable: every trip's first departure, the whole table in each version.
- Only the last 7 nights are kept.
- 51,541 rows in the full table.
  trip_id        TEXT
  route_id       TEXT
  service_id     TEXT   the days the trip runs: WKD, SAT or SUN
  direction_id   TEXT   0 or 1
  trip_headsign  TEXT
  first_departure TEXT   HH:MM:SS on the agency's clock; it may pass 24:00:00
  feed_version   TEXT   the file's version
  feed_start_date TEXT   the first day the version applies, YYYYMMDD
  _batch_id      TEXT   the day the file was published
  _loaded_at     TEXT   when the export run began, UTC

Sample rows of the raw tables: trips, 16 rows, each a JSON array in column order
["trip_id", "route_id", "service_id", "direction_id", "trip_headsign", "first_departure", "feed_version", "feed_start_date", "_batch_id", "_loaded_at"]
["1031777", "4", "WKD", "0", "Southside", "11:25:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["1071372", "1", "SUN", "1", "University", "20:17:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["1784082", "1", "SUN", "1", "Downtown", "09:20:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["1942462", "2", "SUN", "1", "Central Station", "05:37:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["2338412", "9", "SUN", "1", "Northgate", "19:33:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["2726443", "2", "SAT", "0", "Riverside", "26:04:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["3130312", "L4", "SUN", "1", "Northgate", "16:19:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["4191458", "9", "WKD", "1", "Harbor", "23:31:00", "20261002", "20260922", "2026-10-02", "2026-10-03 12:18:05+00"]
["1031777", "4", "WKD", "0", "Southside", "11:25:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["1071372", "1", "SUN", "1", "University", "20:17:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["1784082", "1", "SUN", "1", "Downtown", "09:20:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["1942462", "2", "SUN", "1", "Central Station", "05:37:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["2338412", "9", "SUN", "1", "Northgate", "19:33:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["2726443", "2", "SAT", "0", "Riverside", "26:04:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["3130312", "L4", "SUN", "1", "Northgate", "16:19:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
["4191458", "9", "WKD", "1", "Harbor", "23:31:00", "20261009", "20261009", "2026-10-09", "2026-10-10 12:17:13+00"]
Landed on: 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-09, 2026-10-09


## Target table: trip_actuals
The target table has exactly these columns.
  trip_id        text, KEY, not null   The timetable's trip id; for an extra trip, the id the feed gave. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  service_date   text, KEY, not null   YYYY-MM-DD: the service day the trip belongs to. For a trip the timetable lacks, the agency's calendar day it started on. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  route_id       text, nullable   The timetable's route for the trip. For a trip the timetable lacks, the route the feed gave. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  scheduled_start timestamp, nullable   The timetable's first departure, in UTC. Null for a trip the timetable lacks. TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  actual_start   timestamp, nullable   The first start a vehicle reported, in UTC; null if none. A time before the service day is no departure: null. TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  delay_s        int, nullable   actual_start minus scheduled_start, in whole seconds. Null when either is null. INTEGER, not TEXT. '4' is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  status         enum, nullable   The trip's last reported state. Each supplier's units name a start, an end and a cancellation their own way. One of: completed, started, cancelled. Anything else is null. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  vehicle_id     text, nullable   The fleet number of the vehicle that first started the trip, digits only. Null if no vehicle started it. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  unscheduled    bool, not null   1 for a trip the timetable in force on its service day does not list. INTEGER 1 or 0, nothing else.
- This is the table service planning gets: exactly these columns, 1 row per key.
- After the DAG's last run, every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample input should produce.

## Notes from service planning
- A time past 24:00:00 in the timetable belongs to the day before.
- The agency's clock is 7 hours behind UTC all year.
- A timetable file applies from its start date until the next file's start date.
- A trip with no reported start, end or cancellation has no row.
- The export stamps a whole run's files with the time the run began.

## The rows of the target table those sample rows should produce
{"status": "completed", "delay_s": 417, "trip_id": "2726443", "route_id": "2", "vehicle_id": "2499", "unscheduled": false, "actual_start": "2026-10-04T09:10:57Z", "service_date": "2026-10-03", "scheduled_start": "2026-10-04T09:04:00Z"}
{"status": "completed", "delay_s": 1225, "trip_id": "1071372", "route_id": "1", "vehicle_id": "2545", "unscheduled": false, "actual_start": "2026-10-05T03:37:25Z", "service_date": "2026-10-04", "scheduled_start": "2026-10-05T03:17:00Z"}
{"status": "completed", "delay_s": 300, "trip_id": "1784082", "route_id": "1", "vehicle_id": "2372", "unscheduled": false, "actual_start": "2026-10-04T16:25:00Z", "service_date": "2026-10-04", "scheduled_start": "2026-10-04T16:20:00Z"}
{"status": "completed", "delay_s": 381, "trip_id": "1942462", "route_id": "2", "vehicle_id": "2594", "unscheduled": false, "actual_start": "2026-10-04T12:43:21Z", "service_date": "2026-10-04", "scheduled_start": "2026-10-04T12:37:00Z"}
{"status": "completed", "delay_s": 307, "trip_id": "2338412", "route_id": "9", "vehicle_id": "1362", "unscheduled": false, "actual_start": "2026-10-05T02:38:07Z", "service_date": "2026-10-04", "scheduled_start": "2026-10-05T02:33:00Z"}
{"status": "cancelled", "delay_s": null, "trip_id": "3130312", "route_id": "L4", "vehicle_id": null, "unscheduled": false, "actual_start": null, "service_date": "2026-10-04", "scheduled_start": "2026-10-04T23:19:00Z"}
{"status": "completed", "delay_s": 113, "trip_id": "1031777", "route_id": "4", "vehicle_id": "1340", "unscheduled": false, "actual_start": "2026-10-05T18:26:53Z", "service_date": "2026-10-05", "scheduled_start": "2026-10-05T18:25:00Z"}
{"status": "completed", "delay_s": 54, "trip_id": "4191458", "route_id": "9", "vehicle_id": "1355", "unscheduled": false, "actual_start": "2026-10-07T06:31:54Z", "service_date": "2026-10-06", "scheduled_start": "2026-10-07T06:31:00Z"}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  trip_actuals:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: trip_actuals
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 13:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM trip_actuals   # after the last run, every cell scored

- About 300,000 raw rows across 2 raw tables, landed night by night
- 30 nights of landings; schedule: nightly runs the DAG 30 times, once a night at 13:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: trip_updates keeps the last 5 nights; trips keeps the last 7 nights
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Window functions, CTEs, JSON functions, date functions are built in
- No function is added and none can be: what you write runs as written
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
30 nights, 2026-10-02 to 2026-10-31 (the window 2026-10-02 13:00:00 to 2026-11-01 13:00:00 UTC); `schedule: nightly` runs the DAG 30 times, once a night at 13:00 UTC (cron 0 13 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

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
The starter copies both raw tables and reads the log for its target. It runs on the sample and re-adds every file on the full tables.
```sql
/* dag.yml
dag: the_timetable
schedule: nightly           # 13:00 UTC
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  trip_updates_history:
    materialized: incremental
    depends_on: [trip_updates]
  trips_history:
    materialized: incremental
    depends_on: [trips]
  trip_actuals:
    materialized: table
    depends_on: [trip_updates_history, trips_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: trip_updates_history
SELECT * FROM trip_updates;

-- task: trips_history
SELECT * FROM trips;

-- task: trip_actuals
SELECT trip_id,
       start_date AS service_date,
       route_id,
       NULL AS scheduled_start,
       event_time AS actual_start,
       NULL AS delay_s,
       event_type AS status,
       vehicle_id,
       0 AS unscheduled
FROM trip_updates_history;   -- 1 row per key: a second row for the same key costs 2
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

Drops Mon 26 Oct 16:00 UTC · freezes Sun 01 Nov 16:00 UTC · results post at the freeze · next drop Mon 02 Nov 16:00 UTC. Submit as often as you like; the last one counts.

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

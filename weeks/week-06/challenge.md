# The Dwell

You're a data engineer at a port's container terminal. The terminal charges each shipping line for every day a container sits in its yard, and billing needs one clean row per visit, a container's stay from ship to gate. Each night, a job copies 3 raw tables out of 2 source systems. The yard system provides unit_visit, a change log with a row for every visit that changed or was charged that night, and line_operator, a nightly snapshot of the shipping lines. Billing's tariff feed provides tariff_rate, a rate table that arrives in full on the first night; after that, only the rows that changed arrive. Write the DAG that builds billing's storage charges for the period ending 2026-10-19, from the nightly loads between 2026-09-25 and 2026-10-24.

3 systems write to the yard database, each on its own clock, each filling in only the columns it owns. A hold or a waiver settled late makes billing send that day again. A night's copy that fails is run again by hand, days later. A copy can still be running at the morning run, or come back empty. A new shipping line starts out as a test carrier. Each export tool writes NULL its own way.

## Raw tables
3 raw tables, landed by a nightly copy job. Each column carries the type the yard team documented for it.

### unit_visit
- The change log: a row for every visit that changed or was charged that night.
- Only the last 7 nights are kept.
- 290,765 rows in the full table.
  visit_gkey     TEXT   the visit's key in the yard system, a number
  unit_nbr       TEXT   the container number, ISO 6346
  line_scac      TEXT   the shipping line's 4-letter code
  visit_state    TEXT   discharged, held, gated_out, transshipped
  tariff_cd      TEXT   the storage tariff the visit is charged under
  days_chg       TEXT   days charged that night
  dsch_time      TEXT   when it came off the ship, terminal time
  gate_out_time  TEXT   when it left through the gate, terminal time; NULL until then
  last_upd_time  TEXT   set by the yard system on every change
  remarks        TEXT   JSON
  _batch_id      TEXT   the terminal day the batch copied
  _restated_day  TEXT   the day this row restates
  _loaded_at     TEXT   when the batch was loaded, UTC

Sample rows of the raw tables: unit_visit, 17 rows, each a JSON array in column order
["visit_gkey", "unit_nbr", "line_scac", "visit_state", "tariff_cd", "days_chg", "dsch_time", "gate_out_time", "last_upd_time", "remarks", "_batch_id", "_restated_day", "_loaded_at"]
["97139043", "ZBRU0093353", "FALU", "discharged", "DRY40", "0", "2026-09-27 17:24:32+08", null, "2026-09-27 17:24:32+08", "{\"seal\": \"S5232124\", \"hazmat\": false, \"booking_ref\": \"BK-0509534\"}", "2026-09-27", null, "2026-09-28 02:09:36+00"]
["52781433", "KSTU5842206", "GLNA", "discharged", "DRY40", "0", "2026-09-28 02:16:13+08", null, "2026-09-28 02:16:13+08", "{\"seal\": \"S8171545\", \"hazmat\": false}", "2026-09-27", null, "2026-09-28 02:26:41+00"]
["10880307", "WLDU6047023", "GLNA", "discharged", "HC40", "0", "2026-09-28 04:59:38+08", null, "2026-09-28 04:59:38+08", "{\"seal\": \"S1767151\", \"hazmat\": false, \"booking_ref\": \"BK-3470806\"}", "2026-09-27", null, "2026-09-28 02:28:04+00"]
["12099687", "MRDU-468649-5", "FALU", "discharged", "DRY40", "0", "2026-09-28 14:49:40+08", "\\N", "2026-09-28 14:49:40+08", "{\"seal\": \"S9922198\", \"hazmat\": false, \"booking_ref\": \"BK-7857006\"}", "2026-09-28", null, "2026-09-29 02:22:52+00"]
["94025754", "MRDU8828427", "HANB", "discharged", "DRY40", "0", "2026-09-29 00:44:13+08", null, "2026-09-29 00:44:13+08", "{\"seal\": \"S3776103\", \"hazmat\": false, \"booking_ref\": \"BK-8289088\"}", "2026-09-28", null, "2026-09-29 02:40:01+00"]
["81277157", "ORXU5768141", "FALU", "discharged ", "DRY40", "0", "2026-09-29 12:40:29+08", null, "2026-09-29 12:40:29+08", "{\"seal\": \"S5795809\", \"hazmat\": false}", "2026-09-29", null, "2026-09-30 05:21:18+00"]
["12099687", "MRDU-468649-5", "FALU", "gated_out", "DRY40", "0", "2026-09-28 14:49:40+08", "2026-09-30 12:17:39+08", "2026-09-30 12:17:39+08", "{\"seal\": \"S9922198\", \"hazmat\": false, \"booking_ref\": \"BK-7857006\"}", "2026-09-30", null, "2026-10-01 02:09:34+00"]
["33350664", "CRVU 466100 0", "FALU", "discharged", "DRY40", "0", "2026-09-30 20:58:18+08", null, "2026-09-30 20:58:18+08", "{\"seal\": \"S8276156\", \"hazmat\": true, \"booking_ref\": \"BK-9709503\"}", "2026-09-30", null, "2026-10-01 02:16:31+00"]
["10880307", "WLDU6047023", "GLNA", "gated_out", "HC40", "0", "2026-09-28 04:59:38+08", "2026-10-01 18:03:19+08", "2026-10-01 18:03:19+08", "{\"seal\": \"S1767151\", \"hazmat\": false, \"booking_ref\": \"BK-3470806\"}", "2026-10-01", null, "2026-10-02 02:08:24+00"]
["94025754", "MRDU8828427", "HANB", "gated_out", "DRY40", "0", "2026-09-29 00:44:13+08", "2026-10-02 03:13:12+08", "2026-10-02 03:13:12+08", "{\"seal\": \"S3776103\", \"hazmat\": false, \"booking_ref\": \"BK-8289088\"}", "2026-10-01", null, "2026-10-02 02:15:19+00"]
["52781433", "KSTU 584220 6", "GLNA", "discharged", "DRY40", "1", "2026-09-28 02:16:13+08", null, "2026-09-28 02:16:13+08", "{\"seal\": \"S8171545\", \"hazmat\": false}", "2026-10-02", null, "2026-10-03 02:26:51+00"]
["97139043", "ZBRU0093353", "FALU", "discharged", "DRY40", "1", "2026-09-27 17:24:32+08", null, "2026-09-27 17:24:32+08", "{\"seal\": \"S5232124\", \"hazmat\": false, \"booking_ref\": \"BK-0509534\"}", "2026-10-02", null, "2026-10-03 02:29:54+00"]
["52781433", "KSTU 584220 6", "GLNA", "discharged", "DRY40", "1", "2026-09-28 02:16:13+08", null, "2026-09-28 02:16:13+08", "{\"seal\": \"S8171545\", \"hazmat\": false}", "2026-10-03", null, "2026-10-04 02:20:49+00"]
["81277157", "ORXU5768141", "FALU", "gated_out ", "DRY40", "0", "2026-09-29 12:40:29+08", "2026-10-03 13:19:40+08", "2026-10-03 13:19:40+08", "{\"seal\": \"S5795809\", \"hazmat\": false}", "2026-10-03", null, "2026-10-04 02:27:31+00"]
["97139043", "ZBRU0093353", "FALU", "gated_out", "DRY40", "1", "2026-09-27 17:24:32+08", "2026-10-03 21:42:21+08", "2026-10-03 21:42:21+08", "{\"seal\": \"S5232124\", \"hazmat\": false, \"booking_ref\": \"BK-0509534\"}", "2026-10-03", null, "2026-10-04 02:31:11+00"]
["52781433", "KSTU 584220 6", "GLNA", "gated_out", "DRY40", "-1", "2026-09-28 02:16:13+08", "2026-10-04 21:46:06+08", "2026-10-04 21:46:06+08", "{\"seal\": \"S8171545\", \"hazmat\": false}", "2026-10-04", null, "2026-10-05 02:10:41+00"]
["33350664", "CRVU 466100 0", "FALU", "transshipped", "DRY40", "0", "2026-09-30 20:58:18+08", null, "2026-10-05 03:49:18+08", "{\"seal\": \"S8276156\", \"hazmat\": true, \"booking_ref\": \"BK-9709503\"}", "2026-10-04", null, "2026-10-05 02:40:48+00"]
Landed on: 2026-09-27, 2026-09-27, 2026-09-27, 2026-09-28, 2026-09-28, 2026-09-30, 2026-09-30, 2026-09-30, 2026-10-01, 2026-10-01, 2026-10-02, 2026-10-02, 2026-10-03, 2026-10-03, 2026-10-03, 2026-10-04, 2026-10-04


### tariff_rate
- The rate table, copied whole on the first night.
- After that, only the rates that changed, on the night they change.
- Only the last 2 nights are kept.
- 24 rows in the full table.
  tariff_cd      TEXT
  eff_date       TEXT   the first day the rate applies
  rate_usd       TEXT   USD per charged day
  _batch_id      TEXT
  _loaded_at     TEXT

Sample rows of the raw tables: tariff_rate, 2 rows, each a JSON array in column order
["tariff_cd", "eff_date", "rate_usd", "_batch_id", "_loaded_at"]
["DRY40", "2026-09-19", "22.00", "2026-09-25", "2026-09-26 02:05:52+00"]
["HC40", "2026-09-19", "24.00", "2026-09-25", "2026-09-26 02:10:05+00"]
Landed on: 2026-09-25, 2026-09-25


### line_operator
- A nightly snapshot of the whole shipping lines table.
- Only the latest copy is kept.
- 9,213 rows in the full table.
  line_scac      TEXT   the line's 4-letter code
  line_name      TEXT
  bill_to        TEXT   the code of the party invoiced for the line
  test_flag      TEXT   Y or N
  _batch_id      TEXT
  _loaded_at     TEXT

Sample rows of the raw tables: line_operator, 30 rows, each a JSON array in column order
["line_scac", "line_name", "bill_to", "test_flag", "_batch_id", "_loaded_at"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-09-25", "2026-09-26 02:24:28+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-09-25", "2026-09-26 02:09:35+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-09-25", "2026-09-26 02:16:10+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-09-26", "2026-09-27 02:15:50+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-09-26", "2026-09-27 02:21:14+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-09-26", "2026-09-27 02:06:28+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-09-27", "2026-09-28 02:38:37+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-09-27", "2026-09-28 02:31:46+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-09-27", "2026-09-28 02:19:25+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-09-28", "2026-09-29 02:25:19+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-09-28", "2026-09-29 02:05:22+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-09-28", "2026-09-29 02:05:36+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-09-29", "2026-09-30 04:40:05+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-09-29", "2026-09-30 06:21:39+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-09-29", "2026-09-30 05:32:22+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-09-30", "2026-10-01 02:39:35+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-09-30", "2026-10-01 02:10:05+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-09-30", "2026-10-01 02:21:52+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-10-01", "2026-10-02 02:03:03+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-10-01", "2026-10-02 02:36:25+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-10-01", "2026-10-02 02:03:58+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-10-02", "2026-10-03 02:06:09+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-10-02", "2026-10-03 02:10:15+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-10-02", "2026-10-03 02:38:48+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-10-03", "2026-10-04 02:14:56+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-10-03", "2026-10-04 02:26:25+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-10-03", "2026-10-04 02:26:21+00"]
["GLNA", "Coral Container Line", "P83229", "N", "2026-10-04", "2026-10-05 02:12:13+00"]
["HANB", "Tidal Navigation", "P10547", "Y", "2026-10-04", "2026-10-05 02:38:05+00"]
["falu", "Atlas Navigation", "P42528", "N", "2026-10-04", "2026-10-05 02:27:08+00"]
Landed on: 2026-09-25, 2026-09-25, 2026-09-25, 2026-09-26, 2026-09-26, 2026-09-26, 2026-09-27, 2026-09-27, 2026-09-27, 2026-09-28, 2026-09-28, 2026-09-28, 2026-09-30, 2026-09-30, 2026-09-30, 2026-09-30, 2026-09-30, 2026-09-30, 2026-10-01, 2026-10-01, 2026-10-01, 2026-10-02, 2026-10-02, 2026-10-02, 2026-10-03, 2026-10-03, 2026-10-03, 2026-10-04, 2026-10-04, 2026-10-04


## Target table: storage_charges
The target table has exactly these columns.
  visit_gkey     text, KEY, not null   TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  unit_nbr       text, nullable   The container number in ISO 6346 form: upper case, no spaces. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  visit_state    enum, nullable   The visit's latest state in the source. The yard system and the gate app each name a state their own way. One of: discharged, held, gated_out, transshipped. Anything else is null. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  gate_out_time  timestamp, nullable   When the container left through the gate; null if it has not. A time with no zone is terminal time (UTC+8). TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  booking_ref    text, nullable   booking_ref from the remarks JSON: the last value seen, as text. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  storage_usd    numeric, not null   The days charged added up, each at the rate in force that day. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  storage_in_period_usd numeric, not null   The part of storage_usd charged on days up to the close. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  bill_to        text, nullable   bill_to of the container's line on the terminal day it came off. Upper case. TEXT. A number in this column is wrong. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
- This is the table billing gets: exactly these columns, 1 row per key.
- After the DAG's last run, every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample input should produce.

## Notes from billing
- Visits of a test line are not billed: leave them out.
- The terminal's day runs 06:00 to 06:00 local time (UTC+8).
- A rate applies from its effective day until the next one starts.
- A rate sent again for the same day replaces the earlier one.
- The gate app logs remarks as a line of at most 40 characters.

## The rows of the target table those sample rows should produce
{"bill_to": "P42528", "unit_nbr": "ZBRU0093353", "visit_gkey": "97139043", "booking_ref": "BK-0509534", "storage_usd": "44.00", "visit_state": "gated_out", "gate_out_time": "2026-10-03T13:42:21Z", "storage_in_period_usd": "44.00"}
{"bill_to": "P83229", "unit_nbr": "KSTU5842206", "visit_gkey": "52781433", "booking_ref": null, "storage_usd": "22.00", "visit_state": "gated_out", "gate_out_time": "2026-10-04T13:46:06Z", "storage_in_period_usd": "22.00"}
{"bill_to": "P83229", "unit_nbr": "WLDU6047023", "visit_gkey": "10880307", "booking_ref": "BK-3470806", "storage_usd": "0.00", "visit_state": "gated_out", "gate_out_time": "2026-10-01T10:03:19Z", "storage_in_period_usd": "0.00"}
{"bill_to": "P42528", "unit_nbr": "MRDU4686495", "visit_gkey": "12099687", "booking_ref": "BK-7857006", "storage_usd": "0.00", "visit_state": "gated_out", "gate_out_time": "2026-09-30T04:17:39Z", "storage_in_period_usd": "0.00"}
{"bill_to": "P42528", "unit_nbr": "ORXU5768141", "visit_gkey": "81277157", "booking_ref": null, "storage_usd": "0.00", "visit_state": "gated_out", "gate_out_time": "2026-10-03T05:19:40Z", "storage_in_period_usd": "0.00"}
{"bill_to": "P42528", "unit_nbr": "CRVU4661000", "visit_gkey": "33350664", "booking_ref": "BK-9709503", "storage_usd": "0.00", "visit_state": "transshipped", "gate_out_time": null, "storage_in_period_usd": "0.00"}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  storage_charges:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: storage_charges
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 03:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM storage_charges   # after the last run, every cell scored

- About 300,000 raw rows across 3 raw tables, landed night by night
- 30 nights of landings; schedule: nightly runs the DAG 30 times, once a night at 03:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: unit_visit keeps the last 7 nights; tariff_rate keeps the last 2 nights; line_operator holds the latest night's copy only
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Window functions, CTEs, JSON functions, date functions are built in
- No function is added and none can be: what you write runs as written
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
30 nights, 2026-09-25 to 2026-10-24 (the window 2026-09-25 03:00:00 to 2026-10-25 03:00:00 UTC); `schedule: nightly` runs the DAG 30 times, once a night at 03:00 UTC (cron 0 3 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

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
The starter keeps the raw tables; its target reads the visits. It runs on the sample; the full tables will show what it re-adds.
```sql
/* dag.yml
dag: the_dwell
schedule: nightly           # 03:00 UTC
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  unit_visit_history:
    materialized: incremental
    depends_on: [unit_visit]
  tariff_rate_history:
    materialized: incremental
    depends_on: [tariff_rate]
  line_operator_history:
    materialized: incremental
    depends_on: [line_operator]
  storage_charges:
    materialized: table
    depends_on: [unit_visit_history, tariff_rate_history, line_operator_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: unit_visit_history
SELECT * FROM unit_visit;

-- task: tariff_rate_history
SELECT * FROM tariff_rate;

-- task: line_operator_history
SELECT * FROM line_operator;

-- task: storage_charges
SELECT visit_gkey,
       unit_nbr,
       visit_state,
       gate_out_time,
       json_extract(remarks, '$.booking_ref') AS booking_ref,
       days_chg AS storage_usd,
       days_chg AS storage_in_period_usd,
       NULL AS bill_to
FROM unit_visit_history;   -- 1 row per key: a second row for the same key costs 2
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

Drops Mon 19 Oct 16:00 UTC · freezes Sun 25 Oct 16:00 UTC · results post at the freeze · next drop Mon 26 Oct 16:00 UTC. Submit as often as you like; the last one counts.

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

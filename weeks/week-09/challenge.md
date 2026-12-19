# The Basket

You're a data engineer at a grocery delivery app. A customer orders from a store's shelves in the app, a shopper walks the aisles picking each item and scanning it into the bags, and a driver brings them to the door. Finance needs 1 clean row per order: whether it was delivered, how many items it charged, what they cost, and the tip. The order service provides order_events, a live table with a row each time an order is placed, changed or delivered. The shopper app provides scans, a log with a row for every item scanned into an order. The merchandising system provides prices, a nightly snapshot of the stores' price list. Write the DAG that builds finance's table of the orders placed from 2026-10-16 to 2026-11-14.

Shoppers run 2 releases of the shopper app, each with its own scanner. The stores check every day's scans against the register overnight. The driver app saves a delivery on the phone until it has signal. 3 apps write to the order service, each with its own words and clock. The copy job was patched under pressure more than once.

## Raw tables
3 raw tables, read as each table's notes say. Each column carries the type the store systems team documented for it.

### order_events
- A table of events: a row each time an order or its tip changes.
- Read live from the order service, which deletes old rows on its own.
- Only the last 6 hours are kept.
- 42,594 rows in the full table.
  event_id       TEXT   the order service's id for the event
  order_id       TEXT   the order number, 8 digits
  event          TEXT   placed, delivered, cancelled, reinstated or deleted tip_changed, replacement_declined or replacement_approved
  event_at       TEXT   when it happened, UTC
  detail         TEXT   the tip on placed and tip_changed; the scan_id of a replacement event
  written_at     TEXT   when the order service wrote the row, UTC

Sample rows of the raw tables: order_events, 20 rows, each a JSON array in column order
["event_id", "order_id", "event", "event_at", "detail", "written_at"]
["ev_92b7ed96b491", "27992613", "placed", "2026-10-16T11:11:49Z", "10.00", "2026-10-16 11:11:50+00"]
["ev_94b796c38b64", "27992613", "delivered", "2026-10-16T15:34:06Z", null, "2026-10-16 15:34:06+00"]
["ev_f79ee5949866", "61727553", "placed", "2026-10-16T15:46:08Z", "10.00", "2026-10-16 15:46:10+00"]
["ev_fa744d129eda", "38406663", "placed", "2026-10-16T17:01:46Z", "5.00", "2026-10-16 17:01:46+00"]
["ev_3e8d02a6e3a5", "61727553", "replacement_declined", "2026-10-16T19:19:18Z", "sc_1f588ecacb60", "2026-10-16 19:19:18+00"]
["ev_86d6ded086e6", "61727553", "delivered", "2026-10-16T19:47:36Z", null, "2026-10-16 19:47:36+00"]
["ev_42784408f47c", "37970553", "placed", "2026-10-16T19:52:54Z", "7.50", "2026-10-16 19:52:55+00"]
["ev_03f5cbcd3d8c", "38406663", "delivered", "2026-10-16T21:56:48Z", null, "2026-10-16 21:56:48+00"]
["ev_a315e06285a9", "54838023", "placed", "2026-10-16T22:37:48Z", "15.00", "2026-10-16 22:37:49+00"]
["ev_20bcb3f92ca7", "37970553", "delivered", "2026-10-16T23:31:58Z", null, "2026-10-16 23:32:01+00"]
["ev_035d4d45c956", "54838023", "delivered", "2026-10-17T03:25:20Z", null, "2026-10-17 03:25:21+00"]
["ev_fbe50f67f23f", "56469902", "placed", "2026-10-17T21:18:13Z", "15.00", "2026-10-17 21:18:14+00"]
["ev_9062b9ddee97", "38406663", "tip_changed", "2026-10-17T21:33:48Z", "0.00", "2026-10-17 21:33:49+00"]
["ev_93ec042de708", "11133062", "placed", "2026-10-17T23:15:23Z", "12.00", "2026-10-17 23:15:23+00"]
["ev_03cdadabad0d", "11133062", "cancelled", "2026-10-17T23:20:23Z", null, "2026-10-17 23:20:23+00"]
["ev_a1e8b1bb1463", "34613462", "placed", "2026-10-17T23:53:21Z", "12.00", "2026-10-17 23:53:21+00"]
["ev_6f164c322694", "56469902", "delivered", "2026-10-18T01:04:04Z", null, "2026-10-18 01:04:06+00"]
["ev_da2272f7cc77", "34613462", "replacement_declined", "2026-10-18T02:40:54Z", "sc_fdcda66df912", "2026-10-18 02:40:54+00"]
["ev_a5adc1256981", "34613462", "delivered", "2026-10-18T03:26:46Z", null, "2026-10-18 03:26:47+00"]
["ev_4c442fbecee8", "38406663", "tip_changed", "2026-10-19T05:59:48Z", "12.00", "2026-10-19 05:59:50+00"]
Landed on: 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-18


### scans
- A log: a row for every item a shopper scanned into an order's bags.
- 1 file per UTC day, copied the next morning.
- Only the last 3 nights are kept.
- 223,859 rows in the full table.
  scan_id        TEXT   the shopper app's id for the scan
  order_id       TEXT   the order it was scanned into
  code           TEXT   the item's barcode (UPC), or its produce code (PLU)
  qty            TEXT   how many; for an item sold by the pound, its weight
  weight_lb      TEXT   the scale's weight in pounds, sent by the newer app release
  _batch_id      TEXT   the UTC day of the scans in the file
  _loaded_at     TEXT   when the copy job loaded the file, UTC

Sample rows of the raw tables: scans, 10 rows, each a JSON array in column order
["scan_id", "order_id", "code", "qty", "weight_lb", "_batch_id", "_loaded_at"]
["sc_1f588ecacb60", "61727553", "319393586733", "1", null, "2026-10-16", "2026-10-17 05:12:13+00"]
["sc_1f588ecacb60", "61727553", "319393586733", "1", null, "2026-10-16", "2026-10-17 05:12:13+00"]
["sc_a7213f5b4dd6", "37970553", "842324956362", "4", null, "2026-10-16", "2026-10-17 05:12:13+00"]
["sc_e39660c6fb77", "38406663", "107823261943", "3", null, "2026-10-16", "2026-10-17 05:12:13+00"]
["sc_ef1bca5e10e7", "27992613", "318746927032", "2", null, "2026-10-16", "2026-10-17 05:12:13+00"]
["sc_0df47df87f7b", "54838023", "3597", "1", "2.85", "2026-10-17", "2026-10-18 10:05:06+00"]
["sc_6a29b15ee997", "54838023", "3597", "1", "2.20", "2026-10-17", "2026-10-18 10:05:06+00"]
["sc_03cb22861965", "56469902", "213355012264", "1", null, "2026-10-18", "2026-10-19 04:36:32+00"]
["sc_7d98927f9460", "56469902", "032317750200", "1", null, "2026-10-18", "2026-10-19 04:36:32+00"]
["sc_fdcda66df912", "34613462", "93572", "4", "NULL", "2026-10-18", "2026-10-19 04:36:32+00"]
Landed on: 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-18, 2026-10-18, 2026-10-18, 2026-10-18, 2026-10-18


### prices
- A nightly snapshot of the stores' whole price list.
- Only the latest copy is kept.
- 33,555 rows in the full table.
  code           TEXT   the item's UPC or PLU
  price          TEXT   dollars, per item or per pound
  sold_by        TEXT   each, or lb for an item sold by the pound
  _loaded_at     TEXT   when the copy was taken, UTC

Sample rows of the raw tables: prices, 28 rows, each a JSON array in column order
["code", "price", "sold_by", "_loaded_at"]
["032317750200", "4.99", "each", "2026-10-16 03:56:06+00"]
["107823261943", "2.69", "each", "2026-10-16 03:56:06+00"]
["318746927032", "4.99", "each", "2026-10-16 03:56:06+00"]
["319393586733", "1.19", "each", "2026-10-16 03:56:06+00"]
["3597", "0.69", "lb", "2026-10-16 03:56:06+00"]
["842324956362", "3.09", "each", "2026-10-16 03:56:06+00"]
["93572", "4.09", "each", "2026-10-16 03:56:06+00"]
["032317750200", "4.99", "each", "2026-10-17 03:53:18+00"]
["107823261943", "2.69", "each", "2026-10-17 03:53:18+00"]
["318746927032", "4.99", "each", "2026-10-17 03:53:18+00"]
["319393586733", "1.19", "each", "2026-10-17 03:53:18+00"]
["3597", "0.69", "lb", "2026-10-17 03:53:18+00"]
["842324956362", "3.09", "each", "2026-10-17 03:53:18+00"]
["93572", "4.09", "each", "2026-10-17 03:53:18+00"]
["032317750200", "4.99", "each", "2026-10-18 03:49:35+00"]
["107823261943", "2.69", "each", "2026-10-18 03:49:35+00"]
["318746927032", "4.99", "each", "2026-10-18 03:49:35+00"]
["319393586733", "1.19", "each", "2026-10-18 03:49:35+00"]
["3597", "0.69", "lb", "2026-10-18 03:49:35+00"]
["842324956362", "3.09", "each", "2026-10-18 03:49:35+00"]
["93572", "4.09", "each", "2026-10-18 03:49:35+00"]
["032317750200", "4.99", "each", "2026-10-19 03:49:47+00"]
["107823261943", "2.69", "each", "2026-10-19 03:49:47+00"]
["318746927032", "4.99", "each", "2026-10-19 03:49:47+00"]
["319393586733", "1.19", "each", "2026-10-19 03:49:47+00"]
["3597", "0.69", "lb", "2026-10-19 03:49:47+00"]
["842324956362", "3.09", "each", "2026-10-19 03:49:47+00"]
["93572", "4.09", "each", "2026-10-19 03:49:47+00"]
Landed on: 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-16, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-17, 2026-10-18, 2026-10-18, 2026-10-18, 2026-10-18, 2026-10-18, 2026-10-18, 2026-10-18


## Target table: order_charges
The target table has exactly these columns.
  order_id       text, KEY, not null   The order number, 8 digits. An order support deleted is not an order: no row. TEXT. A number in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  status         enum, not null   cancelled if the order was cancelled and not reinstated, else delivered. A cancelled order is charged nothing: items, subtotal and tip are 0. One of: delivered, cancelled. Anything else is null.
  delivered_at   timestamp, nullable   When the bags were left at the door, in UTC; null if cancelled. TEXT, ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. NULL when the source has no usable value. A right NULL scores +1; a wrong value scores -1.
  items          int, not null   A count of each item, and 1 for each item sold by the pound. A shopper can take an item back out of the bag in the app. INTEGER, not TEXT. '4' is wrong.
  subtotal       numeric, not null   Each item at its price in force when the order was placed. By the pound: the weight times the price, rounded to the cent. A code starting with 2 is a store label: digits 7 to 11 are its price in cents. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
  tip            numeric, not null   The tip the customer set last, in dollars. A number read at 2 decimals, REAL or TEXT. 1 unit off in the last place is wrong.
- This is the table finance gets: exactly these columns, 1 row per key.
- After the DAG's last run, every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample input should produce.

## Notes from finance
- An item's price in force is in the latest price list copied before the order.
- An item not on the price list yet takes the first price listed for it.
- A replacement is charged unless the customer last turned it down.
- A day of scans sent again replaces that day as it was first sent.
- The older app release is still on many shoppers' phones.

## The rows of the target table those sample rows should produce
{"tip": "10.00", "items": 2, "status": "delivered", "order_id": "27992613", "subtotal": "9.98", "delivered_at": "2026-10-16T15:34:06Z"}
{"tip": "10.00", "items": 0, "status": "delivered", "order_id": "61727553", "subtotal": "0.00", "delivered_at": "2026-10-16T19:47:36Z"}
{"tip": "12.00", "items": 3, "status": "delivered", "order_id": "38406663", "subtotal": "8.07", "delivered_at": "2026-10-16T21:56:48Z"}
{"tip": "7.50", "items": 4, "status": "delivered", "order_id": "37970553", "subtotal": "12.36", "delivered_at": "2026-10-16T23:31:58Z"}
{"tip": "15.00", "items": 2, "status": "delivered", "order_id": "54838023", "subtotal": "3.49", "delivered_at": "2026-10-17T03:25:20Z"}
{"tip": "15.00", "items": 2, "status": "delivered", "order_id": "56469902", "subtotal": "17.25", "delivered_at": "2026-10-18T01:04:04Z"}
{"tip": "0.00", "items": 0, "status": "cancelled", "order_id": "11133062", "subtotal": "0.00", "delivered_at": null}
{"tip": "12.00", "items": 0, "status": "delivered", "order_id": "34613462", "subtotal": "0.00", "delivered_at": "2026-10-18T03:26:46Z"}

Every row is a real row. The sample is honest and small. The full tables hold whatever years of production and nightly loads put there.

## Your DAG
/* dag.yml
tasks:
  <name>:
    materialized: table | incremental | snapshot | view | test | sensor
    depends_on: [<raw table>, <name>]
  order_charges:
    depends_on: [<name>]
*/

-- task: <name>
SELECT ...

-- task: order_charges
SELECT ...

How the scheduler runs it:

    for run in schedule(dag.yml):          # every instant the cron names, oldest first (nightly: 06:00 UTC)
        bind each raw table as the landing held it at run.ts
        for task in run_order(tasks):      # after what it depends on
            if not due(task, run) or not trigger_rule(task, states): skip
            build <task> as dag.yml says   # table | incremental | snapshot | view | test | sensor
            run its tests
    
    rows = SELECT * FROM order_charges   # after the last run, every cell scored

- About 300,000 raw rows across 3 raw tables, landed through the window
- 30 nights of landings; schedule: nightly runs the DAG 30 times, once a night at 06:00 UTC, oldest first; any cron inside those nights is yours to set
- A run sees each raw table as the landing held it at the run time: order_events keeps the last 6 hours; scans keeps the last 3 nights; prices holds the latest night's copy only
- 512 MB of memory for the whole schedule; a run that needs more is stopped like an error
- 10-minute cap for the whole schedule, a gate rather than a score
- Write the SQL you know: every dialect the problem pages accept is read here the same way
- Window functions, CTEs, JSON functions, date functions and the functions those dialects share are built in
- Values are compared as stored: TEXT sorts as text until you cast it

## The schedule
30 nights, 2026-10-16 to 2026-11-14 (the window 2026-10-16 06:00:00 to 2026-11-15 06:00:00 UTC); `schedule: nightly` runs the DAG 30 times, once a night at 06:00 UTC (cron 0 6 * * *), oldest first; any cron inside the window is yours to set, on the DAG or on 1 task. Each run names its logical date as {{ ds }}: the day its data interval starts, the batch's day for a nightly run.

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
The starter copies each raw table and reads the order events for its target. It runs on the sample and re-adds every row on the full tables.
```sql
/* dag.yml
dag: the_basket
schedule: nightly           # 06:00 UTC
tasks:                      # depends_on = the edges; materialized: table | incremental | snapshot | view | test | sensor
  order_events_history:
    materialized: incremental
    depends_on: [order_events]
  scans_history:
    materialized: incremental
    depends_on: [scans]
  prices_history:
    materialized: incremental
    depends_on: [prices]
  order_charges:
    materialized: table
    depends_on: [order_events_history, scans_history, prices_history]
*/

-- each file is 1 SELECT, built into a table of the file's name; dag.yml says what it runs after

-- task: order_events_history
SELECT * FROM order_events;

-- task: scans_history
SELECT * FROM scans;

-- task: prices_history
SELECT * FROM prices;

-- task: order_charges
SELECT order_id,
       event AS status,
       event_at AS delivered_at,
       0 AS items,
       0 AS subtotal,
       detail AS tip
FROM order_events_history;   -- 1 row per key: a second row for the same key costs 2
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

Drops Mon 09 Nov 16:00 UTC · freezes Sun 15 Nov 16:00 UTC · results post at the freeze · next drop Mon 16 Nov 16:00 UTC. Submit as often as you like; the last one counts.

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

-- week-9 — NOT SOLVED ON PLATFORM (practice backlog)
-- Starter template from challenge.json:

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

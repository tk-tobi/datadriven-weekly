-- week-6 — NOT SOLVED ON PLATFORM (practice backlog)
-- Starter template from challenge.json:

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

# Week 09 — The Basket

*A shopper walks the store with your grocery order, scanning each item into the bags. Finance needs to know what every basket cost.*

> **Platform Status:** ⬜ **Not solved on DataDriven Weekly** — Archived for future offline practice (week already revealed; no platform submission).

## Scorecard

| Metric | Value |
| --- | --- |
| **Week ID** | `week-9` |
| **Shape** | `batch` |
| **Solved on Platform** | No (`submitted: false`) |
| **Platform Status** | Revealed |
| **Hazard Classes** | `32` |
| **Data Scale / Cadence** | ~300,000 raw rows (`42,594` order events, `223,859` scans, `33,555` prices) over 30 nights (`2026-10-16` to `2026-11-14`; default `nightly` at `06:00 UTC`) |
| **Runtime Cap** | `600s` (10 minutes for full schedule) |

---

## 1. Problem Overview

### Domain Story
You are a data engineer at a grocery delivery app where customers order from store shelves, shoppers scan items into bags, and drivers deliver them. Finance needs 1 clean row per order (`order_charges`) placed from `2026-10-16` to `2026-11-14`, reporting delivery status, billed item count, basket subtotal, and final tip. Three raw tables arrive on very different schedules and retention windows: a live `order_events` table, a daily `scans` log, and a nightly `prices` snapshot.

### Input Contract
3 raw tables (all columns stored as `TEXT`), observed across `2026-10-16 06:00:00` to `2026-11-15 06:00:00 UTC`:
- **`order_events`** (`42,594` full rows; **live table, keeps only the last 6 hours**): 1 row each time an order, replacement, or tip changes. Columns: `event_id`, `order_id` (8 digits), `event` (`placed`, `delivered`, `cancelled`, `reinstated`, `deleted`, `tip_changed`, `replacement_declined`, `replacement_approved`), `event_at` (UTC), `detail` (tip on `placed`/`tip_changed`; `scan_id` on replacement events), `written_at` (UTC).
- **`scans`** (`223,859` full rows; **1 file per UTC day copied next morning, keeps last 3 nights**): 1 row per item scanned into an order's bags. Columns: `scan_id`, `order_id`, `code` (UPC or PLU), `qty` (count, or weight for `lb` items on older app), `weight_lb` (scale weight in pounds from newer app), `_batch_id` (UTC day), `_loaded_at` (UTC).
- **`prices`** (`33,555` full rows; **nightly full snapshot, keeps latest copy only / 1 night**): Store price list. Columns: `code` (UPC or PLU), `price` (dollars per item or per lb), `sold_by` (`each` or `lb`), `_loaded_at` (UTC).

### Output Grain & Target Schema (`order_charges`)
- **Grain:** 1 row per non-deleted `order_id` placed between `2026-10-16` and `2026-11-14`, scored on `SELECT * FROM order_charges` after the final run.

| Column | Type (`SQL`) | Nullability / Key | Rules & Formatting |
| --- | --- | --- | --- |
| `order_id` | `text` (`TEXT`) | **KEY**, NOT NULL | 8-digit order number as `TEXT` (a number is wrong). Support-deleted orders (`deleted`) must have no row. |
| `status` | `enum` (`TEXT`) | NOT NULL | `cancelled` if cancelled and not reinstated, else `delivered`. Cancelled orders charge nothing (`items = 0`, `subtotal = 0.00`, `tip = 0.00`). |
| `delivered_at` | `timestamp` (`TEXT`) | Nullable | When bags were left at the door in UTC (`null` if cancelled). `TEXT`, ISO 8601 in UTC, seconds precision. |
| `items` | `int` (`INTEGER`) | NOT NULL | Count of each item, and `1` for each item sold by the pound (accounting for items removed from bag). Must be `INTEGER`, not `TEXT`. |
| `subtotal` | `numeric` (`NUMERIC`, scale 2) | NOT NULL | Each item at its price in force when the order was placed (`weight * price` rounded to cent for `lb`; codes starting with `2` are store labels where digits 7–11 give price in cents). Read at 2 decimals. |
| `tip` | `numeric` (`NUMERIC`, scale 2) | NOT NULL | Final tip set by the customer in dollars (`0.00` if cancelled). Read at 2 decimals. |

### Execution Constraints
- **Engine & DAG Features:** Scheduled SQL DAG (`/* dag.yml ... */` + `-- task: <name>` `SELECT` blocks) supporting `table`, `incremental`, `snapshot`, `view`, `test`, `sensor`, per-DAG and per-task cron schedules, retries, `trigger_rule`, Jinja variables, and dbt-style tests.
- **SQL Dialect:** Multi-dialect SQL support (*"Write the SQL you know: every dialect the problem pages accept is read here the same way"*), with window functions, CTEs, JSON functions, and date functions built in. `TEXT` sorts lexicographically until cast.
- **Resource Caps:** `600s` (10 minutes) runtime cap and **512 MB** memory cap across the entire schedule.
- **Scoring:** `+1` right value/null, `0` null where source held value, `-1` wrong value, `-2` extra or duplicate-key row. Ties broken by less work per raw row across the whole schedule.

---

## 2. Domain Clues & Anticipated Hazards

- **6-hour retention trap on `order_events`:** The default `schedule: nightly` runs once every 24 hours at `06:00 UTC`, which permanently loses 18 hours of live `order_events` every day. The DAG (or `order_events` ingestion task) must run on a sub-6-hour cron (e.g., `hourly` or `"0 */4 * * *"`) while keeping heavier downstream tasks on an efficient cadence.
- **Two shopper app releases & weighted items:** *"Shoppers run 2 releases of the shopper app, each with its own scanner"* and *"The older app release is still on many shoppers' phones."* Newer releases send `weight_lb` (with `qty = 1`), whereas older releases put weight into `qty` and emit null or literal `"NULL"` in `weight_lb`. Shoppers can also remove items back out of the bag (reversals/negative quantities).
- **Store-label variable-weight barcodes:** *"A code starting with 2 is a store label: digits 7 to 11 are its price in cents."* These items are priced directly from their embedded barcode digits rather than from `prices` (and UPC/PLU leading-zero or whitespace formatting must be normalized).
- **Overnight register reconciliation & scan restatements:** *"The stores check every day's scans against the register overnight"* and *"A day of scans sent again replaces that day as it was first sent."* Sample scans show `_loaded_at = 10:05:06+00` (after `06:00 UTC`) and duplicate `scan_id` rows (`sc_1f588ecacb60`) inside the same batch that must be deduplicated without losing legitimate distinct scans.
- **Offline driver app & multi-app writes:** *"The driver app saves a delivery on the phone until it has signal"* causes late-arriving `delivered` events (`written_at` well after `event_at`); *"3 apps write to the order service, each with its own words and clock"* signals event name synonyms, clock/timezone format differences, and out-of-order arrivals.
- **Order, replacement, and tip state machines:** Orders can be `cancelled` then `reinstated`, or hard-excluded via `deleted`; replacements are charged *unless* the customer's last replacement event for that `scan_id` was `replacement_declined` (vs `replacement_approved`); tips can be updated days after delivery (`tip_changed`).
- **Point-in-time pricing with first-listed fallback:** Each item uses the latest `prices` snapshot copied *before* the order was placed, falling back to the *first* price ever listed for that code if it had not yet appeared on the price list.
- **Patched copy job quirks:** *"The copy job was patched under pressure more than once"* points to inconsistent NULL encodings (`"NULL"` in sample), delayed/replayed batches, and duplicate records across runs.

---

## 3. Solution Status

`solution.sql` currently contains only the unmodified starter template from `challenge.json`, and no submission was made on DataDriven Weekly before the week froze and revealed.

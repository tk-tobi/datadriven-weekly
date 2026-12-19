# Week 05 — The Close

*A payments company is closing its books. The numbers come out of 30 nightly copies of its production database, and the landing does not keep them for long.*

> **Platform Status:** ⬜ **Not solved on DataDriven Weekly** — Archived for future offline practice (week already revealed; no platform submission).

## Scorecard

| Metric | Value |
| --- | --- |
| **Week ID** | `week-5` |
| **Shape** | `batch` |
| **Solved on Platform** | No (`submitted: false`) |
| **Platform Status** | Revealed |
| **Hazard Classes** | `35` |
| **Data Scale / Cadence** | ~300,000 raw rows (`281,166` payments, `350` FX rates, `18,487` merchants) over 30 nights (`2026-09-18` to `2026-10-17`; default `nightly` at `03:00 UTC`) |
| **Runtime Cap** | `600s` (10 minutes for full schedule) |

---

## 1. Problem Overview

### Domain Story
You are a data engineer at a card payments company where a nightly copy job lands changes from the production database into 3 raw tables with short retention windows. Finance is closing its books through `2026-10-12` and needs 1 clean row per payment in `fct_payments`. You must author a scheduled SQL DAG (`dag.yml` plus `-- task:` SQL blocks) spanning `2026-09-18` through `2026-10-17`, where each run sees only the snapshot of the raw landing tables present at that run's timestamp.

### Input Contract
3 raw tables (all columns stored as `TEXT`), landed night by night over 30 nights (`2026-09-18 03:00:00` to `2026-10-18 03:00:00 UTC`):
- **`raw_payments`** (`281,166` full rows; **keeps last 7 nights**): Nightly copy of every payment that changed that day. Columns: `payment_id`, `merchant_id`, `amount` (minor units), `currency` (ISO 4217), `status`, `settled` (minor units paid out that night), `created_at`, `captured_at`, `updated_at`, `metadata` (JSON), `_batch_id`, `_correction_for`, `_loaded_at`.
- **`raw_fx_rates`** (`350` full rows; **keeps last 2 nights**): 1 row per currency per business day, published that night. Columns: `rate_date`, `currency`, `usd_rate` (USD per 1 unit), `_batch_id`, `_loaded_at`.
- **`raw_merchants`** (`18,487` full rows; **keeps latest copy only / 1 night**): Full merchants table copied nightly. Columns: `merchant_id`, `name`, `country` (ISO 3166 2-letter), `is_test` (`t` or `f`), `_batch_id`, `_loaded_at`.

### Output Grain & Target Schema (`fct_payments`)
- **Grain:** 1 row per non-test `payment_id`, scored on `SELECT * FROM fct_payments` after the final scheduled run.

| Column | Type (`SQL`) | Nullability / Key | Rules & Formatting |
| --- | --- | --- | --- |
| `payment_id` | `text` (`TEXT`) | **KEY**, NOT NULL | `pay_` + 8 chars. Must be `TEXT` (a number is wrong). Duplicate key costs `-2`. |
| `status` | `enum` (`TEXT`) | Nullable | Payment's last state in source (2 processors write different words). One of `authorized`, `captured`, `failed`, `voided`, `disputed`; else `null`. |
| `amount_usd` | `numeric` (`NUMERIC`, scale 2) | Nullable | USD at the FX rate of the creation day (UTC). ISO 4217 minor units (`JPY` = 0, `KWD` = 3, standard = 2). Read at 2 decimals (`REAL` or `TEXT`). |
| `settled_usd` | `numeric` (`NUMERIC`, scale 2) | NOT NULL | Everything paid out for the payment, in USD at the same creation-day rate. Read at 2 decimals. |
| `settled_in_period_usd` | `numeric` (`NUMERIC`, scale 2) | NOT NULL | Portion of `settled_usd` belonging to the close period (through `2026-10-12`). Read at 2 decimals. |
| `captured_at` | `timestamp` (`TEXT`) | Nullable | When captured (`null` if never captured). Naive times are UTC. `TEXT`, ISO 8601 in UTC, seconds precision. |
| `order_ref` | `text` (`TEXT`) | Nullable | `order_ref` from `metadata` JSON, as last known, as `TEXT`. |
| `merchant_country` | `text` (`TEXT`) | Nullable | Merchant's country on the day the payment was created, uppercase `TEXT`. |

### Execution Constraints
- **Engine & DAG Features:** SQL DAG defined via `/* dag.yml ... */` and `-- task: <name>` `SELECT` blocks supporting `table`, `incremental` (`append`, `merge`, `delete+insert`, `insert_overwrite`), `snapshot` (`timestamp`, `check`), `view`, `test`, `sensor`, custom cron schedules, `retries`/`retry_delay`, `trigger_rule`, Jinja variables (`{{ ds }}`, `{{ this }}`, `{% if is_incremental() %}`), and dbt-style tests.
- **SQL Capabilities:** Window functions, CTEs, JSON functions, and date functions built in; no custom UDFs can be added; values are compared as stored (`TEXT` sorts lexicographically until cast).
- **Resource Caps:** `600s` (10 minutes) runtime cap and **512 MB** memory cap across the entire 30-night schedule.
- **Scoring:** `+1` right value/null, `0` null where source held value, `-1` wrong value, `-2` extra or duplicate-key row. Ties broken by less work per raw row across the whole schedule.

---

## 2. Domain Clues & Anticipated Hazards

- **Aggressive landing retention windows:** `raw_merchants` keeps only 1 night, `raw_fx_rates` only 2 nights, and `raw_payments` 7 nights. Incremental history tables or snapshots are mandatory so earlier copies and historical merchant attributes survive through the 30-day window.
- **Late-running, partial, and empty copies:** *"A copy can still be running when a run starts, or arrive empty."* Sample rows already show `_loaded_at` timestamps at `04:26:36+00` and `06:07:17+00` — after the default `03:00 UTC` nightly schedule — requiring sensors, retries, or a shifted/more frequent schedule so late or mid-flight copies are not missed or treated as complete.
- **Failed nights and restated days (`_correction_for`):** *"A night that fails, or a day with wrong figures, is sent again days later."* Restated batches must replace the original day's figures (especially nightly `settled` amounts) rather than double-summing them, and re-landed FX rates replace earlier ones for the same `rate_date`.
- **Nightly incremental payouts & close-period cutoff:** `settled` represents minor units paid out *that night* (sample `pay_ps8ppu1l` settles `1522` on `09-20` and `1941` on `09-22`, totaling `3463`), and loads continue 5 days past the `2026-10-12` close (through `2026-10-17`) to distinguish `settled_usd` from `settled_in_period_usd`.
- **Point-in-time merchant country (SCD Type 2) and test exclusion:** `merchant_country` must reflect the merchant's country *on the day the payment was created* (and sample shows lowercase `"de"` requiring uppercasing), while payments belonging to test merchants (`is_test = 't'`) must be excluded completely.
- **FX rate carry-forward & ISO 4217 minor units:** Business-day FX rates leave weekend/holiday gaps (*"A day with no rate uses the latest earlier rate"*), and minor-unit scaling must respect ISO 4217 exponents (`JPY` = 0, `KWD` = 3, standard = 2).
- **Multi-service writes, schema meaning shifts & support DB patches:** *"3 services write to the database, each in its own format and on its own clock, and each records only what it knows. Columns changed meaning, and old rows were never updated. Support fixes stuck payments in the database"* — expect processor-specific status synonyms (`Captured`, etc.), sparse updates, historical column-meaning changes, and direct support edits that may not advance `updated_at`.
- **Heterogeneous NULLs & 40-char `metadata` truncation:** *"Each export tool writes NULL its own way"* (sample contains literal `"\\N"`) and *"The landing column for metadata is 40 characters wide"* — truncated JSON will break naive `json_extract` calls and requires safe extraction plus carrying forward the last known `order_ref`.

---

## 3. Solution Status

`solution.sql` currently contains only the unmodified starter template from `challenge.json`, and no submission was made on DataDriven Weekly before the week froze and revealed.

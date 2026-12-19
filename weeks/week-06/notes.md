# Week 06 — The Dwell

*A container terminal bills shipping lines for every day a container sits in its yard. The raw tables keep only a few nights.*

> **Platform Status:** ⬜ **Not solved on DataDriven Weekly** — Archived for future offline practice (week already revealed; no platform submission).

## Scorecard

| Metric | Value |
| --- | --- |
| **Week ID** | `week-6` |
| **Shape** | `batch` |
| **Solved on Platform** | No (`submitted: false`) |
| **Platform Status** | Revealed |
| **Hazard Classes** | `36` |
| **Data Scale / Cadence** | ~300,000 raw rows (`290,765` unit visits, `24` tariff rates, `9,213` line operators) over 30 nights (`2026-09-25` to `2026-10-24`; default `nightly` at `03:00 UTC`) |
| **Runtime Cap** | `600s` (10 minutes for full schedule) |

---

## 1. Problem Overview

### Domain Story
You are a data engineer at a port's container terminal that bills shipping lines for every day a container sits in its yard. Billing needs 1 clean row per container visit (`storage_charges`) covering the period ending `2026-10-19`, built from 3 nightly raw tables copied out of 2 source systems (the yard system and billing's tariff feed). You must write a scheduled SQL DAG over the 30 nightly loads from `2026-09-25` to `2026-10-24`, where each run sees only what the raw tables retain at that instant.

### Input Contract
3 raw tables (all columns stored as `TEXT`), landed night by night over 30 nights (`2026-09-25 03:00:00` to `2026-10-25 03:00:00 UTC`):
- **`unit_visit`** (`290,765` full rows; **keeps last 7 nights**): Change log with a row for every visit that changed or was charged that night. Columns: `visit_gkey`, `unit_nbr` (ISO 6346), `line_scac` (4-letter code), `visit_state`, `tariff_cd`, `days_chg` (days charged that night), `dsch_time` (terminal time), `gate_out_time` (terminal time, `NULL` until gated out), `last_upd_time`, `remarks` (JSON), `_batch_id` (terminal day), `_restated_day`, `_loaded_at` (UTC).
- **`tariff_rate`** (`24` full rows; **keeps last 2 nights**): Full rate table on night 1; thereafter only changed rows on the night they change. Columns: `tariff_cd`, `eff_date`, `rate_usd`, `_batch_id`, `_loaded_at`.
- **`line_operator`** (`9,213` full rows; **keeps latest copy only / 1 night**): Nightly full snapshot of shipping lines. Columns: `line_scac`, `line_name`, `bill_to`, `test_flag` (`Y` or `N`), `_batch_id`, `_loaded_at`.

### Output Grain & Target Schema (`storage_charges`)
- **Grain:** 1 row per billable (non-test-line) `visit_gkey`, scored on `SELECT * FROM storage_charges` after the final scheduled run.

| Column | Type (`SQL`) | Nullability / Key | Rules & Formatting |
| --- | --- | --- | --- |
| `visit_gkey` | `text` (`TEXT`) | **KEY**, NOT NULL | Visit key from yard system as `TEXT` (a number is wrong). Duplicate key costs `-2`. |
| `unit_nbr` | `text` (`TEXT`) | Nullable | Container number in ISO 6346 form: uppercase, no spaces (and no separator punctuation such as hyphens). |
| `visit_state` | `enum` (`TEXT`) | Nullable | Latest visit state in source (yard system and gate app name states differently). One of `discharged`, `held`, `gated_out`, `transshipped`; else `null`. |
| `gate_out_time` | `timestamp` (`TEXT`) | Nullable | When the container left through the gate (`null` if not). Naive times are terminal time (`UTC+8`). `TEXT`, ISO 8601 in UTC, seconds precision. |
| `booking_ref` | `text` (`TEXT`) | Nullable | `booking_ref` from `remarks` JSON: last value seen, as `TEXT`. |
| `storage_usd` | `numeric` (`NUMERIC`, scale 2) | NOT NULL | Total `days_chg` priced at the tariff rate in force on each charged day. Read at 2 decimals (`REAL` or `TEXT`). |
| `storage_in_period_usd` | `numeric` (`NUMERIC`, scale 2) | NOT NULL | Portion of `storage_usd` charged on terminal days up to the close (`2026-10-19`). Read at 2 decimals. |
| `bill_to` | `text` (`TEXT`) | Nullable | `bill_to` of the container's shipping line on the terminal day it was discharged, uppercase `TEXT`. |

### Execution Constraints
- **Engine & DAG Features:** SQL DAG defined via `/* dag.yml ... */` and `-- task: <name>` `SELECT` blocks supporting `table`, `incremental`, `snapshot`, `view`, `test`, `sensor`, custom cron schedules, retries, `trigger_rule`, Jinja templates (`{{ ds }}`, `{{ this }}`, `{% if is_incremental() %}`), and dbt-style tests.
- **SQL Capabilities:** Window functions, CTEs, JSON functions, and date functions built in; no custom UDFs; values compared as stored (`TEXT` sorts lexicographically until cast).
- **Resource Caps:** `600s` (10 minutes) runtime cap and **512 MB** memory cap across the entire 30-night schedule.
- **Scoring:** `+1` right value/null, `0` null where source held value, `-1` wrong value, `-2` extra or duplicate-key row. Ties broken by less work per raw row across the whole schedule.

---

## 2. Domain Clues & Anticipated Hazards

- **Non-midnight terminal day (06:00–06:00 UTC+8):** *"The terminal's day runs 06:00 to 06:00 local time (UTC+8)."* In the sample, a discharge at `2026-09-28 02:16:13+08` belongs to terminal day `2026-09-27`. Both point-in-time `bill_to` lookups (discharge terminal day) and close-period attribution depend on converting timestamps to `UTC+8` and subtracting 6 hours.
- **First-night-only tariff baseline & short retention:** `tariff_rate` lands in full only on night 1 (`2026-09-25`) and keeps only 2 nights; missing night 1 permanently loses baseline rates. A rate re-sent for the same effective day replaces the earlier one, and each rate stays active until the next `eff_date`.
- **Late, mid-flight, empty, and manually re-run copies:** *"A copy can still be running at the morning run, or come back empty"* and *"A night's copy that fails is run again by hand, days later."* Sample `_loaded_at` values include `04:40:05+00`, `05:21:18+00`, and `06:21:39+00` (all past `03:00 UTC`), necessitating sensors, retries, or a resilient schedule and watermark.
- **Restatements (`_restated_day`) & negative day credits:** *"A hold or a waiver settled late makes billing send that day again"* requires superseding restated days without double-counting, while sample `visit_gkey = 52781433` shows `days_chg = "-1"` (a credit reducing prior charged days from 2 to 1).
- **Test carrier graduation & casing mismatches:** *"A new shipping line starts out as a test carrier"* and *"Visits of a test line are not billed: leave them out"* imply `test_flag` (`Y`/`N`) can change over time across `line_operator` snapshots (also note lowercase `"falu"` in `line_operator` vs `"FALU"` in `unit_visit`).
- **Three source systems with partial writes and separate clocks:** *"3 systems write to the yard database, each on its own clock, each filling in only the columns it owns."* Expect differing `visit_state` vocabularies between yard system and gate app, trailing whitespace (`"discharged "`), sparse columns that shouldn't wipe prior `booking_ref`, and out-of-order `last_upd_time`.
- **Container number normalization, NULL sentinels & 40-char `remarks` truncation:** Sample `unit_nbr` includes hyphens (`MRDU-468649-5`) and spaces (`CRVU 466100 0`) that must be stripped to ISO 6346; export tools write NULL differently (`"\\N"` in sample); and *"The gate app logs remarks as a line of at most 40 characters"* causes truncated JSON that breaks naive `json_extract`.

---

## 3. Solution Status

`solution.sql` currently contains only the unmodified starter template from `challenge.json`, and no submission was made on DataDriven Weekly before the week froze and revealed.

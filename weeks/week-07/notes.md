# Week 07 — The Timetable

> Reconciling multi-supplier GTFS-RT transit event logs against weekly versioned GTFS timetables across 30 nightly DAG runs with short raw retention windows.

## Scorecard

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-7` |
| **Shape** | `batch` (SQL DAG) |
| **Rank** | **3 / 9** (33.3rd percentile · Bronze · 120 pts) |
| **Final Score & Accuracy** | **0.9446** (`94.46%` · `917,871 / 971,685` pts) |
| **Work** | `1.2x median` |
| **Runtime** | `280.966s` (cap: `600s`) |
| **Scheduled Runs** | `30 / 30` succeeded (`2026-10-02` to `2026-10-31`) |
| **Keys Matched** | `107,853 / 107,965` (`99.90%`) |
| **Spurious / Duplicate Rows** | `306` spurious (`-612` pts) / `0` duplicate |
| **Submissions** | `2` (Sub #234 sanity timeout; Sub #235 scored) |

---

## 1. Problem Overview

A city bus and light rail agency ingests nightly exports from two upstream systems and needs **1 clean row per executed or cancelled trip** (`trip_actuals`) for service planning across the 30-day window **2026-10-02 to 2026-10-31**.

- **Two hardware suppliers (`bus` and `rail`)**: independent clocks (seconds vs. milliseconds vs. ISO timestamps with local offsets), unstandardized event vocabularies (`start`/`Departed`, `end`/`ARRIVED`, `cancel`/`Cancelled`), and inconsistent fleet number formatting.
- **Disconnected reporting & late exports**: vehicles that lose connectivity buffer events and flush them days later; nightly exports stamp every file with the export run's start time (`_loaded_at`) and load `rail` last — meaning a morning DAG run can see `bus` without `rail` under the same `_loaded_at` watermark.
- **Versioned timetables**: published whole roughly once a week, sometimes days ahead of `feed_start_date`, sometimes re-sent with fixes for the same `feed_start_date`, and sometimes opened in a planner's spreadsheet (introducing `.0` numeric IDs, dropped seconds, and dashed dates).

### Raw Tables & Retention Windows

| Raw Table | Granularity | Full Volume | Landing Retention | Key Columns |
| :--- | :--- | ---: | :--- | :--- |
| `trip_updates` | Event log: 1 row per reported `start`, `end`, or `cancel`; 1 file/calendar day cut at agency midnight (`UTC-7`) | `248,460` rows | **5 nights** | `update_id`, `trip_id`, `start_date`, `route_id`, `vehicle_id`, `event_type`, `schedule_relationship`, `event_time`, `feed`, `_batch_id`, `_loaded_at` |
| `trips` | Full timetable snapshot per publication version; `first_departure` in `HH:MM:SS` on agency clock (may exceed `24:00:00`) | `51,541` rows | **7 nights** | `trip_id`, `route_id`, `service_id`, `direction_id`, `trip_headsign`, `first_departure`, `feed_version`, `feed_start_date`, `_batch_id`, `_loaded_at` |

### Schedule & Cadence

- **Calendar window**: 30 nights, `2026-10-02` through `2026-10-31` (`2026-10-02 13:00:00` to `2026-11-01 13:00:00 UTC`).
- **Default schedule**: `nightly` at `13:00 UTC` (`0 13 * * *`), executed oldest-first with each run seeing raw tables strictly as they stood at `run.ts`.
- **Agency timezone**: fixed `UTC-7` year-round (`25,200` seconds behind UTC). Timetable times past `24:00:00` belong to the preceding service day.

### Output Grain & Target Schema (`trip_actuals`)

Grain: **1 row per `(trip_id, service_date)`** for trips with at least one reported start, end, or cancellation.

| Column | Type | Constraints | Semantics |
| :--- | :--- | :--- | :--- |
| `trip_id` | `TEXT` | **PK**, `NOT NULL` | Timetable `trip_id` (or feed's ID for unscheduled trips). |
| `service_date` | `TEXT` | **PK**, `NOT NULL` | `YYYY-MM-DD` service day; for unscheduled trips, agency calendar day it started on. |
| `route_id` | `TEXT` | Nullable | Route from the timetable version in force on `service_date`; falls back to feed route for unscheduled trips. |
| `scheduled_start` | `TEXT` (ISO 8601 UTC) | Nullable | Timetable `first_departure` converted to UTC (`YYYY-MM-DDTHH:MM:SSZ`); `NULL` if unscheduled. |
| `actual_start` | `TEXT` (ISO 8601 UTC) | Nullable | Earliest valid `start` event in UTC; timestamps before the service day are invalid (`NULL`). |
| `delay_s` | `INTEGER` | Nullable | `actual_start - scheduled_start` in whole seconds (negative for early departures); `NULL` if either is `NULL`. |
| `status` | `TEXT` (enum) | Nullable | Last reported state: `completed`, `started`, `cancelled`, or `NULL`. |
| `vehicle_id` | `TEXT` | Nullable | Digits-only fleet number of the vehicle that first started the trip; `NULL` if never started. |
| `unscheduled` | `INTEGER` (bool) | `NOT NULL` | `1` if unlisted in the timetable in force on `service_date`, else `0`. |

### Execution & Scoring Constraints

- **Resources**: `512 MB` memory and `10 minutes` (`600s`) wall budget across the entire 30-run schedule.
- **SQL dialect**: built-in SQLite SQL (CTEs, window functions, JSON/date functions); no custom UDFs.
- **Scoring**: `+1` per exact cell (including correct `NULL`), `0` for `NULL` where source had a value, `-1` per wrong value, `-2` per spurious or duplicate key row. Strict type checking (`TEXT` vs. `INTEGER`). Efficiency (`work` per raw row) breaks accuracy ties.

---

## 2. Solution Architecture & Design Rationale

The DAG in [`solution.sql`](solution.sql) uses a classic **two-layer incremental history + full-rebuild mart** pattern across 3 tasks on the default `nightly` (`13:00 UTC`) schedule:

```mermaid
flowchart LR
    subgraph Raw["Raw Landing (Short Retention)"]
        TU["trip_updates (5-night retention)"]
        TR["trips (7-night retention)"]
    end

    subgraph History["Incremental History Layer (merge + >= watermark)"]
        TUH["trip_updates_history (unique_key: update_id)"]
        TRH["trips_history (unique_key: trip_id, feed_version, feed_start_date, _batch_id, _loaded_at)"]
    end

    subgraph Mart["trip_actuals (materialized: table — rebuilt nightly)"]
        CLEAN["tu0 / tu1 / vfast+vstrip / tu2 (normalize IDs, epochs, enums, digits-only vehicles)"]
        TT["tt_raw / tt / tt_d / files / in_force / vers (dedup versions, build effective-date intervals)"]
        EV["ev (resolve missing start_date via late-trip lookup)"]
        AGG["agg / grp (single-pass GROUP BY with packed printf sort keys)"]
        JOIN["base / joined / calc / calc2 / final (as-of timetable join, UTC conversion, delay_s)"]
    end

    TU --> TUH
    TR --> TRH
    TUH --> CLEAN
    TRH --> TT
    CLEAN --> EV
    TT --> EV
    EV --> AGG
    AGG --> JOIN
    TT --> JOIN
```

### Task-by-Task Walkthrough

1. **`trip_updates_history` (`incremental`, `merge`, `unique_key: [update_id]`, lines 20–28)**
   - **History preservation**: `trip_updates` evicts files after 5 nights, so persisting an incremental history table is mandatory to retain the full 30-day event log (reaching `209,939` deduplicated rows by Run 29).
   - **Inclusive `>=` watermark (`_loaded_at >= coalesce(max(_loaded_at), '')`)**: Because `bus` and `rail` files from the same export run share `_loaded_at` while `rail` lands last, a strict `>` watermark permanently skips late `rail` rows. Re-reading `>=` captures the trailing half of split loads on the next run.
   - **Deduplication**: `SELECT DISTINCT` combined with `incremental_strategy: merge` on `unique_key: [update_id]` collapses both in-file polling overlaps (`relanded`) and cross-day manual re-exports (`stale_rt`). Notably, on late-landing nights (Runs 7, 20, and 25) where no new batch arrived yet, `merge` collapsed prior duplicate `update_id` rows (`-178`, `-62`, and `-47` rows) without dropping any trips.

2. **`trips_history` (`incremental`, `merge`, composite `unique_key`, lines 30–38)**
   - **History preservation**: `trips` retains only 7 nights; `trips_history` captures all 6 weekly/restated timetable publications (`51,490` rows across Runs 0, 7, 15 [×2], 21, and 29).
   - **Composite `unique_key` (`[trip_id, feed_version, feed_start_date, _batch_id, _loaded_at]`)**: Keying on `feed_version` alone would overwrite or discard amended re-publications for the same start date (`version_restated`). Including `_batch_id` and `_loaded_at` preserves every publication so downstream logic can deterministically pick the latest publication per `feed_start_date`.

3. **`trip_actuals` (`table`, lines 40–192)**
   - **Full nightly rebuild**: Because late `end` events arrive days after `start` (`late_end`), `rail` arrives after the morning run (`rail_late`), and timetable restatements/late files arrive after the service day (`version_restated`, `feed_late`), rebuilding `trip_actuals` from both history tables automatically heals prior days without complex incremental backfill state.
   - **Event normalization (`tu0`, `tu1`, `vraw`/`vfast`/`vstrip`/`vmap`, `tu2`, lines 42–96)**:
     - Trims `trip_id` and strips trailing `.0`, normalizes `start_date` across compact/dashed/slashed formats with calendar validity verification via SQLite `date(...)`.
     - Parses `event_time` across epoch seconds (9–11 digits), epoch milliseconds (`>= 12` digits), float epochs, and ISO-8601 strings (`strftime('%s', replace(et, 'T', ' '))`).
     - Maps multilingual/supplier event vocabularies (`event_type` + `schedule_relationship`) to `started` / `completed` / `cancelled`, and neutralizes text NULL tokens (`\N`, `null`, `none`, `n/a`, etc.).
     - Uses a `vfast` fast-path for pure-digit `vehicle_id` strings so the recursive character-stripping CTE (`vstrip`) only executes on non-digit fleet strings (`BUS...`, `RAIL...`, padded strings).
   - **Timetable versioning (`tt_raw`, `tt`, `tt_d`, `files`, `in_force`, `vers`, lines 97–134, 162)**:
     - Identifies each publication by `fkey = _loaded_at || '|' || _batch_id`, normalizes `feed_start_date` to `YYYY-MM-DD`, and picks the latest publication (`ORDER BY la DESC, bid DESC`) per `feed_start_date` (`in_force`) to handle amended re-sends (`version_restated`).
     - Builds half-open effective intervals `[fsd, nfsd)` using `lead(fsd) OVER (ORDER BY fsd)` (`vers`), preventing early-published schedules (`version_ahead`) from taking effect prematurely.
   - **Service-day imputation (`late`, `ev`, lines 135–144)**:
     - Splits `tu2` via `UNION ALL` so only rows with `sd IS NULL` join `late` (`max(dep_secs)` per `tid`), shifting `00:00–03:59` local-time reports back one day if `l.mx >= 86400`.
   - **Single-pass trip aggregation (`agg`, `grp`, lines 145–161)**:
     - Replaces multiple window sorts with one `GROUP BY tid, svc`, using zero-padded `printf(...)` packed sort keys (`lastkey` for latest `status`, `vehkey` for earliest starting `vehicle_id`, `rkey` for earliest non-null feed `route_id`).
   - **As-of join & UTC/delay math (`base`, `joined`, `calc`, `calc2`, `final`, lines 163–192)**:
     - Joins each `(tid, svc)` to the `vers` interval covering `svc`, then to `tt_d` on `(tid, fkey)` to determine `listed`, `tt_rte`, and `dep_secs`.
     - Computes `day0 = strftime('%s', svc) + 25200` (`UTC-7` midnight), adds `dep_secs` (natively handling `>= 24:00:00`), prefers timetable route over stale poller cache (`rt_route_stale`), applies a ±24h guardrail (`calc2`) for spreadsheet-truncated `>24h` times, and guarantees 1 row per `(trip_id, service_date)` (`final`).

### Submission Evolution

| Submission | Submitted (UTC) | Sanity Status | Sanity Runtime | Projected Full Pace | Key Changes |
| :--- | :--- | :--- | ---: | ---: | :--- |
| **#234** | `2026-10-28 23:24` | `timeout` (stopped at run 10/30, `failed_task: trip_actuals`) | `57.007s` | `337.6s` | Initial complete implementation: append-only histories, 6-CTE timetable parser (`tt0..tt5`), 3 separate `row_number()` CTEs (`last_ev`, `first_veh`, `feed_route`), correlated subquery for `in_force`, recursive `vstrip` on all vehicles. |
| **#235** *(scored)* | `2026-10-29 00:48` | `ok` (30/30 runs, `20,158` rows, `120.4 MB`) | `50.815s` | `296.2s` *(actual: `280.966s`)* | Switched histories to `merge` + `SELECT DISTINCT` (cutting `trip_updates_history` size by >50% by run 9); added `vfast`; collapsed 3 window CTEs into 1 `GROUP BY` (`agg`) with packed `printf` keys; replaced correlated `in_force` subquery with `vers` `lead()` join; compressed `tt0..tt5` into `tt_raw` + `tt`. |

**Critical regression introduced in #235**: Submission #234's `tt3`/`tt4`/`tt5` colon-splitting parser **handled `HH:MM` (seconds dropped)** by defaulting `ss0` to `'0'` when only one colon existed. While compressing `tt0..tt5` into `tt_raw` + `tt` in #235 to beat the timeout, the rewrite required two colons (`core GLOB '[0-9]*:[0-9][0-9]:[0-9][0-9]*'`), inadvertently dropping every `HH:MM` departure to `NULL`.

---

## 3. Scoring & Per-Field Accuracy

| Field | Possible | Correct | Wrong | Missed | Accuracy % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `trip_id` | 107,965 | 107,853 | 0 | 112 | **99.90%** |
| `service_date` | 107,965 | 107,853 | 0 | 112 | **99.90%** |
| `route_id` | 107,965 | 107,853 | 0 | 112 | **99.90%** |
| `unscheduled` | 107,965 | 107,853 | 0 | 112 | **99.90%** |
| `actual_start` | 107,965 | 107,660 | 176 | 129 | **99.72%** |
| `status` | 107,965 | 107,138 | 715 | 112 | **99.23%** |
| `vehicle_id` | 107,965 | 105,468 | 2,368 | 129 | **97.69%** |
| `delay_s` | 107,965 | 85,889 | 128 | 21,948 | **79.55%** |
| `scheduled_start` | 107,965 | 84,350 | 47 | 23,568 | **78.13%** |
| **Total / Net** | **971,685** | **921,917** | **3,434** | **46,334** | **94.46%** *(net `917,871` after `-612` spurious penalty)* |

**Forensic decomposition of the `53,814` lost points (`5.54%`)**:
- **~`45,292` pts (`4.66%`)** — `HH:MM` time-format regression in Submission #235 (`23,456` missed `scheduled_start` + `21,836` missed `delay_s` on the `2026-10-23` timetable version).
- **`4,736` pts (`0.49%`)** — Leading zeros not stripped from `vehicle_id` (`2,368` wrong values × 2-pt swing from `+1` to `-1`).
- **~`3,786` pts (`0.39%`)** — `date_omitted` midnight boundary + `clock_reset` 1980 unscheduled leak (`715` wrong `status`, `306` spurious rows [`-612` pts], `112` missed keys, `176` wrong `actual_start`, `47` wrong `scheduled_start`, `128` wrong `delay_s`).

Notice that `route_id` and `unscheduled` achieved **0 wrong values across all 107,965 trips**, proving that timetable version selection, `.0` ID stripping, dashed `feed_start_date` parsing, and late-feed recovery all joined cleanly.

---

## 4. Hazard Analysis (Post-Reveal)

All **31 hazards** from `artifacts/my_status.json`, sorted by `Handled` (`false` first), then ascending `Survived %` and descending `Records`:

| # | Hazard | Rate | Records | Survived % | Handled | Threatens |
| :-: | :--- | ---: | ---: | ---: | :-: | :--- |
| 1 | `static_dates` — Start dates with dashes | 20.6% | 23,469 | 78.2% | No | `scheduled_start`, `route_id`, `delay_s` |
| 2 | `time_forms` — Times in 3 forms in the files | 38.4% | 43,362 | 88.0% | No | `scheduled_start`, `delay_s` |
| 3 | `feed_late` — Trips file after the run began | 8.1% | 9,071 | 89.0% | No | `route_id`, `scheduled_start`, `delay_s`, `unscheduled` |
| 4 | `decimal_ids` — Trip ids with .0 on the end | 6.6% | 6,779 | 90.0% | No | `route_id`, `scheduled_start`, `unscheduled`, `delay_s` |
| 5 | `header_rows` — A heading row kept as data | 0.0% | 0 | 100.0% | No | — |
| 6 | `version_ahead` — Announced ahead of its day | 5.3% | 3,954 | 92.2% | Yes | `scheduled_start`, `delay_s`, `route_id` |
| 7 | `retimed` — A trip retimed in a later file | 17.2% | 18,296 | 92.5% | Yes | `scheduled_start`, `delay_s` |
| 8 | `date_omitted` — The day left off the row | 25.0% | 7,642 | 92.8% | Yes | `service_date`, `trip_id`, `status`, `actual_start`, `delay_s`, `route_id` |
| 9 | `vehicle_forms` — Fleet numbers in other forms | 14.0% | 13,477 | 93.2% | Yes | `vehicle_id` |
| 10 | `clock_reset` — A unit clock not yet set | 2.5% | 2,495 | 93.8% | Yes | `actual_start`, `delay_s` |
| 11 | `changeover` — A relief bus took over | 4.7% | 5,123 | 94.3% | Yes | `vehicle_id`, `actual_start`, `delay_s` |
| 12 | `rt_route_stale` — A route id the poller cached | 10.0% | 10,253 | 94.5% | Yes | `route_id` |
| 13 | `null_tokens` — NULL written as text | 25.0% | 25,930 | 94.7% | Yes | `vehicle_id`, `route_id` |
| 14 | `late_landing` — Exported after the run began | 23.8% | 23,202 | 94.7% | Yes | `status`, `actual_start`, `vehicle_id`, `route_id` |
| 15 | `early_departure` — Left ahead of its time | 9.5% | 10,357 | 94.7% | Yes | `delay_s` |
| 16 | `rerouted` — A trip moved to a new route | 1.3% | 1,391 | 94.7% | Yes | `route_id` |
| 17 | `relanded` — The same row twice in a file | 20.0% | 21,538 | 94.8% | Yes | `status`, `vehicle_id` |
| 18 | `epoch_forms` — Times as millis or ISO text | 18.0% | 19,355 | 94.8% | Yes | `actual_start`, `delay_s`, `status`, `vehicle_id` |
| 19 | `past_midnight` — A trip past 24:00:00 | 11.1% | 12,435 | 94.8% | Yes | `service_date`, `scheduled_start`, `delay_s` |
| 20 | `event_words` — Start and end, in other words | 14.0% | 15,181 | 94.9% | Yes | `status`, `actual_start`, `vehicle_id`, `delay_s` |
| 21 | `trip_padding` — Trip ids with blanks | 5.0% | 5,502 | 94.9% | Yes | `trip_id`, `service_date`, `route_id`, `scheduled_start` |
| 22 | `sparse_vehicle` — End rows with no fleet number | 21.6% | 23,472 | 95.0% | Yes | `vehicle_id` |
| 23 | `stale_rt` — Old rows sent in a newer file | 8.0% | 8,523 | 95.0% | Yes | `status`, `service_date` |
| 24 | `date_forms` — Dates with dashes in them | 12.0% | 12,667 | 95.1% | Yes | `service_date`, `trip_id` |
| 25 | `cancel_reversed` — Withdrawn, then it ran | 2.1% | 2,178 | 95.1% | Yes | `status`, `vehicle_id`, `actual_start` |
| 26 | `two_nights` — Reported across 2 files | 10.8% | 11,593 | 95.7% | Yes | `status`, `actual_start`, `vehicle_id` |
| 27 | `late_end` — Its end came in days later | 7.9% | 8,296 | 97.0% | Yes | `status` |
| 28 | `cancelled` — A cancelled trip | 4.5% | 4,867 | 97.5% | Yes | `status`, `vehicle_id`, `actual_start` |
| 29 | `rail_late` — Rail rows after the run began | 15.1% | 13,412 | 98.4% | Yes | `status`, `actual_start`, `vehicle_id`, `delay_s` |
| 30 | `added_trip` — An unplanned extra trip | 5.0% | 5,567 | 98.9% | Yes | `route_id`, `scheduled_start`, `unscheduled`, `delay_s` |
| 31 | `version_restated` — A file sent again, amended | 1.1% | 1,108 | 99.6% | Yes | `scheduled_start`, `delay_s` |

### What Went Wrong & Root Causes

Because the single `HH:MM` regression broke `scheduled_start` and `delay_s` on **~21.7% of all rows** (`23,456 / 107,965`), every uniformly distributed hazard suffered a **~4.8% survival ceiling drag** (`21.7% × 2/9`). Below are all 21 hazards with `handled == false` or `survived_pct < 95%`, separated into the **5 direct code bugs** and the **co-occurring / collateral hazards**.

#### Direct Code Bugs

1. **`time_forms` — Times in 3 forms in the files (`88.0%`, `43,362` recs, `handled: false`)**
   - **Hidden pattern**: Timetable `first_departure` appears in 3 formats across versions: `HH:MM:SS`, 1-digit hours `H:MM:SS`, and seconds-omitted `HH:MM` (produced by the planners' spreadsheet tool).
   - **Failure example**: `trip_id=7885502`, `start_date=20261025`, `event_time=1793007274288` → `scheduled_start`: got `None`, expected `2026-10-26T09:28:00Z`.
   - **Root cause (`solution.sql:120–129`)**: `tt` only matches `core GLOB '[0-9]*:[0-9][0-9]:[0-9][0-9]*'` (two colons) or 6-digit `HHMMSS`. While 1-digit hours (`7:05:00`) succeeded (confirmed by `win` on `2026-10-11`), every `HH:MM` value (one colon) fell through to `NULL`, wiping out `scheduled_start` and `delay_s` for the entire `2026-10-23` timetable version (`~23,456` trips).
   - **Exact fix**: Restore the one-colon `HH:MM` branch (defaulting seconds to `0`) in `tt`:
     ```sql
     WHEN core GLOB '[0-9]*:[0-9][0-9]' AND NOT core GLOB '*:*[^0-9]*' THEN
       dayoff + (CAST(substr(core, 1, instr(core, ':') - 1) AS INTEGER)
         + CASE WHEN pm = 1 AND CAST(substr(core, 1, instr(core, ':') - 1) AS INTEGER) < 12 THEN 12
                WHEN am = 1 AND CAST(substr(core, 1, instr(core, ':') - 1) AS INTEGER) = 12 THEN -12 ELSE 0 END) * 3600
       + CAST(substr(core, instr(core, ':') + 1, 2) AS INTEGER) * 60
     ```

2. **`vehicle_forms` — Fleet numbers in other forms (`93.2%`, `13,477` recs, `handled: true`)**
   - **Hidden pattern**: Fleet numbers are entered with leading zeros (`02372`), surrounding blanks, or supplier prefixes (`BUS`, `RAIL`).
   - **Failure example**: No single-field `example` recorded (`vehicle_id` field shows `2,368` wrong values globally).
   - **Root cause (`solution.sql:79–92`)**: `vfast` (`SELECT veh, veh AS vclean ... WHERE veh GLOB '[0-9]*' AND NOT veh GLOB '*[^0-9]*'`) and `vstrip` strip letters/spaces and `.0`, but **never strip leading zeros**. Pure-digit strings like `'02372'` pass straight through unchanged instead of `'2372'`.
   - **Exact fix**: Normalize leading zeros in `vmap` via `CASE WHEN vclean <> '' THEN coalesce(nullif(ltrim(vclean, '0'), ''), '0') END` (or `CAST(CAST(vclean AS INTEGER) AS TEXT)`).

3. **`date_omitted` — The day left off the row (`92.8%`, `7,642` recs, `handled: true`)**
   - **Hidden pattern**: Rail units read `start_date` from an operating-day register that clears at midnight until depot restart, leaving `start_date = NULL` on post-midnight reports — exactly the events whose calendar day is one day ahead of their service day. The service day must be resolved to the candidate day whose scheduled departure is nearest the report.
   - **Failure example**: No `example` emitted (`win` on `2026-10-22` shows `start` with `start_date=20261022` and `end` with `start_date=NULL`), but field counts reveal `715` wrong `status`, `306` spurious rows, `112` missed keys, `176` wrong `actual_start`, and `47` wrong `scheduled_start`.
   - **Root cause (`solution.sql:135–144`)**: `ev` only shifts a `start_date IS NULL` report back one day when `((u.et_s - 25200) % 86400) < 14400 AND coalesce(l.mx, 0) >= 86400`. Any trip scheduled **before midnight** (e.g., `23:30:00`, `dep_secs = 84,600 < 86,400`) that crosses midnight and emits a post-midnight `end` (or delayed `start`) with `start_date = NULL` fails `l.mx >= 86400` and is assigned to the **next** calendar day. That severs `end` from its `start` (`status` stuck at `started`), creates spurious rows on days the trip didn't run, drops keys when `start` itself slipped past midnight, and corrupts the next day's `actual_start` (even triggering `calc2`'s `±86400` shift on `scheduled_start`).
   - **Exact fix**: For `sd IS NULL` rows, evaluate candidate service days `d ∈ {cal_day - 1, cal_day}` against the in-force timetable departure `day0(d) + dep_secs` (and/or any observed `start` event for the same `tid` within a trailing window) and select the candidate minimizing `abs(et_s - scheduled_start_s)`.

4. **`clock_reset` — A unit clock not yet set (`93.8%`, `2,495` recs, `handled: true`)**
   - **Hidden pattern**: Newly booted units report trips before GPS clock sync, stamping `event_time` in `1970` or `1980` while keeping the real event and `vehicle_id`.
   - **Failure example**: `win` shows `event_time=1487` (`1970`); `1980` epochs (`315532800`, 9 digits) are the failure path.
   - **Root cause (`solution.sql:62, 173, 176`)**: `tu1` accepts any 9–11 digit integer as `et_s`, so `1980` (`315532800`) passes into `et_s`. For scheduled trips, `first_valid_start` (`et_s >= day0`) filters it out, **but for unscheduled trips (`j.listed = 0`), `calc` uses `first_any_start`**, leaking `1980` into both `actual_start` and `service_date` (`1979-12-31`/`1980-01-01`). It can also corrupt `ev` when combined with `date_omitted`.
   - **Exact fix**: Null out implausible epochs immediately in `tu1` (e.g., `< 1577836800` [2020-01-01]) and enforce `et_s >= day0` uniformly for both scheduled and unscheduled trips.

5. **`header_rows` — A heading row kept as data (`100.0%` on `0` recs, `handled: false`)**
   - **Hidden pattern**: Some `trips` publications retain the CSV header line as a data row where every column holds its own column name, including `_loaded_at = '_loaded_at'`.
   - **Failure example**: `records: 0, possible: 0` (header rows map to no ground-truth trip key, hence `survived_pct = 100.0%` yet `handled: false`).
   - **Root cause (`solution.sql:30–37, 116`)**: `trips_history` only checks `WHERE trip_id IS NOT NULL` and does not exclude header rows at ingestion. Because `'_loaded_at' > '2026-...'` in ASCII (`95 > 50`), ingesting a header row before the final run would **permanently poison `max(_loaded_at)`** and stall all future timetable loads. Downstream `tt_raw` (`line 116`) also checks `tid0 NOT IN (..., 'trip_id')` case-sensitively without `lower()`.
   - **Exact fix**: Filter header rows at the incremental boundary in `trips_history` (and `trip_updates_history`):
     ```sql
     WHERE trip_id IS NOT NULL
       AND lower(trim(trip_id)) <> 'trip_id'
       AND (_loaded_at IS NULL OR _loaded_at GLOB '[0-9][0-9][0-9][0-9]-*')
     ```

#### Co-Occurring `handled: false` Hazards & `< 95%` Collateral Drag

- **`static_dates` (`78.2%`, `23,469` recs, `handled: false`, `win: None`)**: One timetable version (`2026-10-23`) wrote `feed_start_date` with dashes (`2026-10-23` vs `20261023`). Failure example: `trip_id=7885502`, `start_date=20261025`, `scheduled_start` got `None`, expected `2026-10-26T09:28:00Z`. **Root cause**: `solution.sql:101,112` *did* normalize `2026-10-23` correctly (proven by `0` wrong `route_id` and `0` wrong `unscheduled`), but that exact `2026-10-23` file also carried `HH:MM` times (`time_forms`), dropping 2 of 9 cells (`7/9 ≈ 77.8%`, plus cancelled rows with legitimate `NULL` delay → `78.2%`) on every row of the version. **Fix**: Fixed automatically by adding the `HH:MM` branch in `tt`.
- **`feed_late` (`89.0%`, `9,071` recs, `handled: false`)**: A new timetable file landed after the `13:00 UTC` run after the old version had rotated out of the 7-night landing window. Failure example: `trip_id=2167984`, `start_date=20261030`, `scheduled_start` got `None`, expected `2026-10-31T01:09:00Z`. **Root cause**: `trips_history` actually caught both late loads (Run 15 `+17,174` and Run 29 `+8,592`; `win` on `2026-10-16` and `0` wrong `unscheduled`), but Oct 30 fell under the `2026-10-23` (`HH:MM`) version. **Fix**: Fix `HH:MM` in `tt`, and add a `sensor` (or `retries` with `retry_delay`) on `trips` so a late file on the *final* night cannot be missed.
- **`decimal_ids` (`90.0%`, `6,779` recs, `handled: false`)**: Planner spreadsheet exports append `.0` to numeric `trip_id`s (`7041203.0`). No direct failure example (`win` on `2026-10-16`); `solution.sql:99` stripped `.0` cleanly (`0` wrong `unscheduled`/`route_id`), but half of affected rows lived in the `HH:MM` timetable version, dragging survival to `90.0%`. **Fix**: Fix `HH:MM` in `tt` (and optionally generalize `.0` stripping with `rtrim` / regex-like checks for `.00`).
- **`changeover` (`94.3%`, `5,123` recs, `handled: true`)**: Relief bus reports a second `start`; example `start_date=20261028`, `scheduled_start` got `None`, expected `2026-10-28T13:00:00Z` (collateral `HH:MM`). Also note a subtle edge case in `vehkey` (`solution.sql:151`): prioritizing valid `et_s` ahead of arrival order means if the *first* bus had `clock_reset` and the *relief* bus had a valid clock, `vehkey` picks the relief bus instead of the first vehicle.
- **Collateral `HH:MM` drag on 12 otherwise-solved hazards (`92.2%–94.9%`, all `handled: true`)**:
  - `version_ahead` (`92.2%`, `3,954` recs; example `2026-10-30`, `scheduled_start=None`) — early-published timetable version handled cleanly via `vers` intervals; dragged by Oct 30 `HH:MM`.
  - `retimed` (`92.5%`, `18,296` recs; example `2026-10-26`, `scheduled_start=None`) — as-of join handled retimed trips; dragged by `2026-10-23` `HH:MM`.
  - `rt_route_stale` (`94.5%`, `10,253` recs; no example) & `rerouted` (`94.7%`, `1,391` recs; no example) — timetable route priority yielded **0 wrong `route_id`** globally; dragged by `HH:MM`.
  - `null_tokens` (`94.7%`, `25,930` recs; example `2026-10-26`, `scheduled_start=None`) — `\N`/`NULL` markers neutralized; dragged by `HH:MM`.
  - `late_landing` (`94.7%`, `23,202` recs; example `2026-10-27`, `scheduled_start=None`) — `>=` watermark + full rebuild captured late exports; dragged by `HH:MM`.
  - `early_departure` (`94.7%`, `10,357` recs; no example) — negative `delay_s` preserved without clamping; dragged whenever `scheduled_start` was `NULL` under `HH:MM`.
  - `relanded` (`94.8%`, `21,538` recs; example `2026-10-29`, `scheduled_start=None`) — `SELECT DISTINCT` + `merge` on `update_id` deduplicated in-file repeats; dragged by `HH:MM`.
  - `epoch_forms` (`94.8%`, `19,355` recs; example `2026-10-25`, `scheduled_start=None`) — seconds, millis, and ISO-with-colon offsets (`-07:00`) parsed cleanly; dragged by `HH:MM`. *(Hardening note: SQLite `strftime('%s', ...)` returns `NULL` for colonless offsets like `-0700` if they ever appear.)*
  - `past_midnight` (`94.8%`, `12,435` recs; example `2026-10-25`, `scheduled_start=None`) — `day0 + dep_secs` handled `>= 24:00:00` directly; dragged by `HH:MM`.
  - `event_words` (`94.9%`, `15,181` recs; example `2026-10-30`, `scheduled_start=None`) — supplier vocabularies mapped cleanly; dragged by `HH:MM`.
  - `trip_padding` (`94.9%`, `5,502` recs; example `2026-10-29`, `scheduled_start=None`) — `trim(trip_id)` eliminated fixed-width padding (`0` wrong `unscheduled`); dragged by `HH:MM`.

### What Worked Well

- **`version_restated` (`99.6%`)**: Keying `trips_history` on `(trip_id, feed_version, feed_start_date, _batch_id, _loaded_at)` and selecting the newest publication per `feed_start_date` via `row_number() OVER (PARTITION BY fsd ORDER BY la DESC, bid DESC)` cleanly superseded amended timetable re-sends.
- **`added_trip` (`98.9%`)**: Left-joining the as-of timetable version and falling back to the feed's `route_id` with `scheduled_start = NULL`, `delay_s = NULL`, `unscheduled = 1` achieved `0` wrong `unscheduled` flags across all `107,965` trips.
- **`rail_late` (`98.4%`)**: Using an inclusive `_loaded_at >= max(_loaded_at)` watermark with `incremental_strategy: merge` on `update_id` seamlessly recovered trailing `rail` loads that shared `_loaded_at` with earlier `bus` files.
- **`cancelled` (`97.5%`) & `cancel_reversed` (`95.1%`)**: Preserving cancellation-only trips with `NULL` departure/vehicle fields while letting later `start`/`end` events win `lastkey` handled both outright cancellations and recovered trips.
- **`late_end` (`97.0%`) & `two_nights` (`95.7%`)**: Accumulating full event history and rebuilding `trip_actuals` nightly automatically reconciled trips split across midnight files and depot-buffered arrivals delivered days late.
- **`date_forms` (`95.1%`), `stale_rt` (`95.0%`), `sparse_vehicle` (`95.0%`)**: Normalizing `start_date` before grouping, deduplicating re-exported `update_id`s, and extracting `vehicle_id` specifically from `start` events (ignoring `NULL` vehicles on `end` rows) worked as designed — with `0` duplicate output rows.

---

## 5. Key Takeaways

1. **Never drop parser edge cases during a performance refactor — test every format variant locally.** Compressing `tt0..tt5` into `tt_raw` + `tt` to pass the sanity timeout accidentally dropped the `HH:MM` (no-seconds) branch that Submission #234 already handled, costing `4.66` percentage points of accuracy (`~45,292` points) and turning a `~99.1%` solution into `94.46%`.
2. **Filter bad/header rows *before* updating incremental watermarks.** Letting a CSV header row (`_loaded_at = '_loaded_at'`) enter an incremental history table can poison `max(_loaded_at)` (since `'_' > '2'` in ASCII) and silently halt all downstream ingestion. Always validate watermark columns (`GLOB '[0-9][0-9][0-9][0-9]-*'`) inside the incremental task itself.
3. **Resolve missing foreign keys (`start_date IS NULL`) by nearest-match scoring, not rigid thresholds.** Hardcoding `dep_secs >= 86400` missed every `23:xx` trip whose `end` crossed midnight without a `start_date`, cascading into wrong `status`, spurious rows, missed keys, and shifted `scheduled_start`. Computing `abs(event_time - candidate_scheduled_start)` across `{cal_day - 1, cal_day}` handles both `23:xx` and `24:xx+` trips uniformly.
4. **Canonicalize numeric-looking text identifiers completely, including leading zeros.** Stripping non-digits and `.0` from `vehicle_id` left `'02372'` distinct from `'2372'` (`2,368` wrong cells). Whenever a spec says "digits only" for fleet/numeric IDs, explicitly strip leading zeros (`ltrim(x, '0')`).
5. **Apply sanity bounds to timestamps once at the staging layer — not selectively downstream.** Rejecting pre-2020 epochs (catching both `1970` and 9-digit `1980` GPS clock resets) in `tu1` prevents garbage timestamps from leaking into secondary code paths like unscheduled trips (`first_any_start`) and `date_omitted` fallbacks.

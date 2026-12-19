# Week 12 — The Shot

> Building a 30-day scheduled SQL DAG over injection-molding PLC shot counters, tablet scrap logs, and ephemeral nightly planning snapshots to produce one clean production ledger per job.

## Scorecard

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-12` |
| **Shape** | `batch` (SQL DAG) |
| **Rank** | **1 / 3** (`200` finish pts, top 33.3%) |
| **Final Score & Accuracy** | **0.8905** (`44,680 / 50,176` net pts; `47,428 / 50,176` cells exact = `94.52%`, `2,748` wrong, `0` missed) |
| **Work** | `1.6x median` |
| **Runtime** | `142.38s` (cap: `600s`; sanity pace: `73.3s`, est. memory: `301.2 / 512 MB`) |
| **Scheduled Runs** | `60` (`0 6,18 * * *` — 30 full nightly + 30 `jobs_history`-only 18:00 UTC runs; `60 / 60` succeeded) |
| **Keys Matched** | **7,168 / 7,168** (`100.00%`) |
| **Spurious / Duplicate Rows** | `0 / 0` (`0` penalty pts) |
| **Submissions** | `1` (`#324` on `2026-12-02T17:40:04Z`, sanity `ok` in `38.48s`) |

---

## 1. Problem Overview

### Domain Story
A plastic injection-molding manufacturer operates presses across multiple plants, each instrumented by different contractors and legacy/new data collectors. Each press cycle (**shot**) produces one part per active mold hollow (**cavity**). Over the 30-day production window **`2026-11-06` to `2026-12-05`**, planning needs a single consolidated production table (`job_output`) with one row per production job reporting its total shots, total parts made, net scrap parts, start timestamp, and run hours.

Real-world plant telemetry quirks are baked into the problem statement:
- Controllers use 16-bit shot counters that wrap around and reset to `0` on power loss; busy controllers fail to reply (`quality != 192`); two makes of data collectors read the same 16-bit register differently.
- Operators key jobs in late (repaired by shift leads in a later daily file) or on numeric-only panels; interrupted jobs resume later on the same or a different press.
- Quality operators log scrap by count or weight (across plant-specific unit conventions), issue negative reversals, and book late scrap after sorting suspect lots days later.
- Raw landings are ephemeral and nightly copy jobs occasionally arrive late or skip a morning.

### Raw Tables & Retention Windows

All columns in all three raw tables arrive typed as `TEXT` and are landed by a nightly copy job:

| Raw Table | Granularity | Full-Table Rows | Landing Retention | Key Columns |
| :--- | :--- | ---: | :--- | :--- |
| `shot_counts` | Machine poll every 2h + every job change | 61,909 | **Last 3 nights** | `machine`, `job`, `counter`, `quality`, `read_at`, `_batch_id`, `_loaded_at` |
| `scrap_tickets` | One row per scrap booking event | 9,410 | **Last 3 nights** | `ticket_id`, `job`, `qty`, `unit`, `booked_at`, `_batch_id`, `_loaded_at` |
| `jobs` | Nightly snapshot of jobs on the floor | 28,683 | **Latest copy only** | `job`, `part`, `cavities`, `part_weight_g`, `job_type`, `_loaded_at` |

### Schedule & Cadence
- **Window:** 30 nights, `2026-11-06 06:00:00` to `2026-12-06 06:00:00 UTC`.
- **Default schedule:** `nightly` (`0 6 * * *` — 30 runs at `06:00 UTC`), customizable per DAG or per task via cron.
- Each scheduled run sees each raw table strictly as the landing zone held it at `run.ts` (or at sensor/retry resolution time).

### Target Schema: `job_output`

**Grain:** Exactly 1 row per production `job` that recorded at least one valid read in the window. Mold tryouts (`job_type = 'trial'`) and jobs that never ran must be excluded.

| Column | Type | Nullability | Semantics & Rules |
| :--- | :--- | :--- | :--- |
| `job` | `TEXT` (KEY) | Not null | Canonical `J` + 6 digits. Exact identity key; duplicate or spurious row costs `-2`. |
| `part` | `TEXT` | Nullable | Part number produced by the job (`NULL` if no usable value). |
| `shots` | `INTEGER` | Not null | Total counter rise across consecutive same-job valid reads on every machine the job ran on. |
| `parts_made` | `INTEGER` | Not null | `SUM(interval_shots * cavities)` using the latest `jobs` snapshot taken before each shot. |
| `scrap_parts` | `INTEGER` | Not null | Net scrap booked against the job (`0` if none); weighed scrap converted via `part_weight_g` to whole parts; negative tickets subtract. |
| `started_at` | `TIMESTAMP` (`TEXT`) | Not null | Earliest valid read of the job in UTC, ISO-8601 seconds precision (`YYYY-MM-DDTHH:MM:SSZ`). |
| `run_hours` | `NUMERIC` | Not null | Hours elapsed across counted same-job read intervals, rounded to 2 decimal places. |

### Constraints & Scoring
- **Resource caps:** `512 MB` memory and `10 minutes` runtime across the entire schedule.
- **Scoring:** `+1` exact value (including exact `NULL`), `0` missed (`NULL` when non-null expected), `-1` wrong value, `-2` spurious or duplicate key row. Strict type checking (`INTEGER` vs `TEXT`). Ties broken by lower work per raw row.

---

## 2. Solution Architecture & Design Rationale

The DAG in `solution.sql` uses a **3-sensor → 3-incremental-history → 1-mart** architecture scheduled on `"0 6,18 * * *"`, with per-task `schedule: nightly` overrides on every task except `jobs_history`:

```mermaid
flowchart LR
    R1["raw: shot_counts<br/>(3-night retention)"] --> S1["wait_shot_counts<br/>(sensor, nightly, 22h, soft_fail)"]
    R1 --> H1["shot_counts_history<br/>(incremental merge: machine, read_at_epoch)"]
    S1 --> H1

    R2["raw: scrap_tickets<br/>(3-night retention)"] --> S2["wait_scrap_tickets<br/>(sensor, nightly, 22h, soft_fail)"]
    R2 --> H2["scrap_tickets_history<br/>(incremental merge: ticket_id)"]
    S2 --> H2

    R3["raw: jobs<br/>(latest snapshot only)"] --> S3["wait_jobs<br/>(sensor, nightly, 22h, soft_fail)"]
    R3 --> H3["jobs_history<br/>(incremental merge: job, loaded_epoch;<br/>06:00 &amp; 18:00 UTC)"]
    S3 --> H3

    H1 --> M["job_output<br/>(table, nightly + 7 schema tests)"]
    H2 --> M
    H3 --> M
```

### Task-by-Task Walkthrough & Design Choices

1. **Dual-Cadence Schedule (`"0 6,18 * * *"`) & Resilient Sensors (`wait_shot_counts`, `wait_scrap_tickets`, `wait_jobs`)**
   - **Why `0 6,18 * * *`?** The first `jobs` snapshot landed on `2026-11-06` around `04:00 UTC` — before the first standard nightly run at `2026-11-07 06:00 UTC`. Because `jobs` retains only the latest copy, waiting until `2026-11-07 06:00` would permanently lose Day 0's snapshot. Leaving `jobs_history` on the DAG's `0 6,18 * * *` schedule fired Run `0` at `2026-11-06 18:00:00 UTC` and captured all **662** Day-0 snapshot rows before they were overwritten overnight. Over all 60 runs, `jobs_history` captured **28,683 / 28,683** raw rows (`100%`).
   - **Why 22h `soft_fail` sensors + `trigger_rule: none_failed`?** Nightly copy jobs occasionally land hours past `06:00 UTC` (`late_file`). Each sensor pokes forward up to `22h` until the expected `_batch_id = '{{ ds }}'` (or `_loaded_at >= '{{ ts }}'` date) arrives. Crucially, `soft_fail: true` paired with `trigger_rule: none_failed` downstream ensured that on `2026-11-12` (Run `11`), when the `jobs` snapshot never arrived (`no_list_that_day`), `wait_jobs` cleanly transitioned to `skipped` rather than failing the DAG and halting `job_output`.
   - **Efficiency tradeoff:** After Run `0`, the remaining 29 runs at `18:00 UTC` added `0` rows to `jobs_history`, and `job_output` rebuilt all 7,168 rows on every nightly run rather than only when needed — pushing work to `1.6x median` (`142.38s` runtime).

2. **`shot_counts_history` (Incremental `merge` on `[machine, read_at_epoch]`)**
   - **Defeating 3-night retention (`across_files`):** Persists every normalized read across the 30-day calendar so multi-day jobs never lose their opening reads.
   - **Canonicalization:**
     - Strips stray header rows (`LOWER(TRIM(machine)) != 'machine'`).
     - Normalizes machine tags (`M-2`, `M-14`, `M14`, `MACHINE 14` → zero-padded `M-002`, `M-014`) so dual-running collectors (`second_collector`) collapse onto one `(machine, read_at_epoch)` key.
     - Normalizes job IDs (`218180`, `J-218180`, `JOB 218180` → `J218180`) to handle numeric-only operator panels (`panel_digits`), mapping idle/placeholder tokens to `NULL`.
     - Canonicalizes 16-bit counters into unsigned `[0, 65535]` (`counter_u16`): negative signed 16-bit readings (`-32768..-1`) shift by `+65536` (`below_zero`, `signed_wrap`), hex values (`0x...`) decode to integer, and values `>= 65536` wrap modulo `65536`.
     - Parses ISO-8601 strings, timezone abbreviations, slash/compact dates, and Unix epoch integers (`s` / `ms` / `us`) into integer `read_at_epoch` (`time_forms`).
     - Flags `quality_ok = 1` for `192` / `0xC0` / `GOOD` (`missed_polls`).
   - **Deterministic upsert (`keyed_late`):** Deduplicates within each batch via `ROW_NUMBER()` ordered by `loaded_epoch DESC, batch_id DESC, quality_ok DESC, non-null counter, non-null job`, and only merges rows into `{{ this }}` when the key is new or has a strictly newer `loaded_epoch` / `batch_id`. When a shift lead re-sends an earlier `job = NULL` read with the corrected job in a later file, the newer file cleanly overwrites the stale row.

3. **`scrap_tickets_history` (Incremental `merge` on `[ticket_id]`)**
   - **Defeating 3-night retention & retries (`scrap_late`, `ticket_twice`):** Retains every ticket across the 30-day window and merges on `ticket_id`, deduplicating retried file transfers while preserving negative-quantity reversal tickets (`scrap_reversed`).
   - **Normalization (`ticket_job_forms`, `unit_words`, `scrap_other_units`):** Normalizes hand-typed job strings identically to `shot_counts_history`, strips inline unit suffixes from `qty`, and maps unit synonyms (`ea`/`pc`/`pcs` → `pcs`, `kg`/`kgs` → `kg`, `g`/`gm` → `g`, `lb`/`lbs` → `lb`, `oz` → `oz`).

4. **`jobs_history` (Incremental `merge` on `[job, loaded_epoch]`)**
   - **Historical snapshot archive (`off_the_list`, `cavity_blocked`):** Appends every distinct `(job, loaded_epoch)` snapshot so jobs that leave the floor remain resolvable for late scrap tickets and final reporting, and mid-job cavity reductions remain trackable over time.
   - Normalizes `part` (`P12345` → `P-12345`), positive integer `cavities`, `part_weight_g` (converting `kg` suffixes if present), and `job_type` (`trial` vs `production`).

5. **`job_output` (Nightly `table` rebuild + 7 dbt tests)**
   - **Consecutive same-job intervals (`valid_reads` → `same_job_intervals`):** Filters to `quality_ok = 1 AND counter_u16 IS NOT NULL` while **retaining `job IS NULL` rows** before computing `LAG(job/counter_u16/read_at_epoch) OVER (PARTITION BY machine ORDER BY read_at_epoch)`. Keeping `NULL` idle rows ensures idle gaps or intervening rush orders break the `prev_job = job` chain (`resumed`), while partitioning by `machine` isolates independent machine counters (`moved_machine`).
   - **Rollover vs. controller restart disambiguation (`job_rates`, `machine_rates`, `interval_shots`):** When `counter_u16 < prev_counter`, both a 16-bit rollover (`65536 - prev + curr`) and a power-loss restart (`curr`) look like a drop. The query estimates each job's empirical shot rate (`job_rate_per_s`) from non-decreasing intervals (falling back to `machine_rates` or `0.8 shots/s`), classifying the drop as a 16-bit wrap only when the wrapped delta is `<= 32768` and consistent with the expected rate (`rate * dt_s * 1.8 + 200`); otherwise it treats the drop as a controller restart and takes `counter_u16` (`counter_wrap`, `signed_wrap`, `controller_restart`).
   - **Temporal cavity attribution (`cav_ordered` → `cav_changes` → `cav_scd`):** Compresses `jobs_history` into an SCD Type 2 table of cavity-change intervals `[valid_from, valid_to)` (with the earliest version starting at `0` so reads slightly before the first snapshot still match) and joins each shot interval on `i.read_at_epoch >= c.valid_from AND i.read_at_epoch < c.valid_to`.
   - **Scrap conversion & final filtering (`job_meta`, `job_scrap`):** Resolves the latest non-null `part`, `part_weight_g`, and `job_type` per job; converts weighed scrap (`kg`/`g`/`lb`/`oz`) to whole parts using `ROUND(...)`; clamps negative totals to `0`; and emits one row per job present in `job_first_read` (`never_ran` excluded) where `COALESCE(m.job_type, 'production') != 'trial'` (`trial_job` excluded).
   - **Post-build tests:** Asserts `unique: job` and `not_null` on `job`, `shots`, `parts_made`, `scrap_parts`, `started_at`, and `run_hours`.

---

## 3. Scoring & Per-Field Accuracy

| Field | Possible | Correct | Wrong | Missed | Accuracy % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `job` | 7,168 | 7,168 | 0 | 0 | **100.00%** |
| `part` | 7,168 | 7,168 | 0 | 0 | **100.00%** |
| `started_at` | 7,168 | 7,044 | 124 | 0 | **98.27%** |
| `run_hours` | 7,168 | 6,550 | 618 | 0 | **91.38%** |
| `shots` | 7,168 | 6,510 | 658 | 0 | **90.82%** |
| `parts_made` | 7,168 | 6,510 | 658 | 0 | **90.82%** |
| `scrap_parts` | 7,168 | 6,478 | 690 | 0 | **90.37%** |
| **Total** | **50,176** | **47,428** | **2,748** | **0** | **94.52%** *(Score: **0.8905**)* |

**Key diagnostic signals from the per-field counts:**
- **`job` & `part` are 100.00% exact (`0` spurious, `0` duplicate, `0` missed):** Every production job was discovered, every `trial` and `never_ran` job was excluded, and every `jobs` snapshot (all 28,683 rows) was captured cleanly.
- **`shots` wrong (`658`) == `parts_made` wrong (`658`):** Not a single job with correct `shots` had wrong `parts_made`. This proves the SCD Type 2 `cav_scd` temporal cavity join had **zero independent errors**.
- **Exact error budget (`2,748` wrong cells):** Almost every error traces to just **four localized parsing bugs**:
  1. `run_suffix` (`-2` suffix dropped on `453` jobs → `453 × 3 = 1,359` errors across `shots`, `parts_made`, `run_hours`).
  2. `clock_1904` (1904-epoch polls discarded → accounts for the remaining `~205` `shots`/`parts_made`, `~165` `run_hours`, and `124` `started_at` errors; the `40`-job gap between `shots` wrong `658` and `run_hours` wrong `618` occurs where dropped interior 1904 polls hid a counter wrap/restart between two surviving ISO job-change reads).
  3. `scrap_shots` (`unit = 'shots'` dropped → `572` `scrap_parts` errors).
  4. `scrap_other_units` (`unit = '#'` missing from `lb` map → accounts for the remaining `690 - 572 = 118` `scrap_parts` errors).

---

## 4. Hazard Analysis (Post-Reveal)

### Complete Hazard Summary (All 29 Hazards)

Sorted by `Survived %` ascending (lowest survival / highest impact first), then `Handled` (`No` before `Yes`):

| Hazard | Rate | Records | Survived % | Handled | Threatens |
| :--- | ---: | ---: | ---: | :---: | :--- |
| `run_suffix` — Run 2 of a job, keyed `-2` | 6.3% | 453 | **56.0%** | No | `shots`, `parts_made`, `run_hours` |
| `cavity_blocked` — Ran 1 short after a mold fix | 4.5% | 326 | **82.0%** | No | `parts_made` |
| `scrap_shots` — Scrap by the shot | 8.0% | 572 | **82.1%** | No | `scrap_parts` |
| `moved_machine` — Moved to a second press | 5.4% | 387 | **82.6%** | No | `shots`, `parts_made`, `run_hours` |
| `resumed` — Set aside, then put back on | 9.0% | 643 | **84.3%** | No | `shots`, `parts_made`, `run_hours` |
| `clock_1904` — Time on a 1904 clock | 14.4% | 1,034 | **85.7%** | No | `shots`, `parts_made`, `started_at`, `run_hours` |
| `controller_restart` — Lost power, back to 0 | 6.6% | 471 | 90.4% | Yes | `shots`, `parts_made` |
| `keyed_late` — A job keyed in late | 13.2% | 947 | 91.2% | Yes | `shots`, `parts_made`, `run_hours`, `started_at` |
| `across_files` — Reads in more than 1 file | 37.9% | 2,717 | **91.3%** | No | `shots`, `parts_made`, `run_hours` |
| `signed_wrap` — Flipped sign at 32,767 | 3.7% | 266 | 91.4% | Yes | `shots`, `parts_made` |
| `scrap_other_units` — Scrap in pounds or grams | 10.3% | 741 | 92.4% | Yes | `scrap_parts` |
| `below_zero` — A count below zero | 17.0% | 1,218 | 92.6% | Yes | `shots`, `parts_made` |
| `missed_polls` — Polls that got no reply | 13.0% | 934 | 92.6% | Yes | `shots`, `parts_made`, `run_hours` |
| `scrap_late` — Scrap found days later | 8.1% | 581 | 92.7% | Yes | `scrap_parts` |
| `late_file` — Copied after the run began | 23.1% | 1,659 | 93.4% | Yes | `shots`, `parts_made`, `run_hours`, `started_at` |
| `ticket_job_forms` — A job typed in by hand | 16.0% | 908 | 93.5% | Yes | `scrap_parts` |
| `counter_wrap` — Rolled past 65,535 to 0 | 5.2% | 375 | 93.6% | Yes | `shots`, `parts_made` |
| `second_collector` — A press under 2 tags | 9.3% | 669 | 93.7% | Yes | `shots`, `parts_made`, `run_hours` |
| `ticket_twice` — The same ticket twice | 8.0% | 387 | 93.9% | Yes | `scrap_parts` |
| `running_count` — A count that starts above 0 | 100.0% | 7,165 | **94.5%** | No | `shots`, `parts_made` |
| `off_the_list` — A job no longer on the floor | 95.3% | 6,829 | 94.6% | Yes | `part`, `parts_made`, `scrap_parts`, `job` |
| `no_list_that_day` — A day the jobs list never came | 3.5% | 250 | 94.6% | Yes | `part`, `parts_made` |
| `unit_words` — Parts written `ea` or `pc` | 14.0% | 490 | 94.7% | Yes | `scrap_parts` |
| `scrap_reversed` — Scrap taken back off | 5.5% | 395 | 94.7% | Yes | `scrap_parts` |
| `scrap_weighed` — Scrap put on a scale | 29.2% | 2,092 | 94.8% | Yes | `scrap_parts` |
| `time_forms` — Time as a count of seconds | 21.8% | 1,561 | 95.0% | Yes | `shots`, `parts_made`, `run_hours` |
| `panel_digits` — Keyed on a number pad | 20.8% | 1,494 | 96.4% | Yes | `job`, `shots`, `parts_made`, `run_hours`, `started_at` |
| `trial_job` — A mold tryout | 3.6% | 0 | **100.0%** | No* | `job` |
| `never_ran` — Released, never run | 5.7% | 0 | **100.0%** | No* | `job` |

> *Note on `Survived %`:* The grader scores all 7 columns (`records × 7`) for every job touched by a hazard. Because overall cell accuracy is `94.52%`, even a perfectly handled hazard averages `~92–95%` survival due to co-occurring bugs on the same jobs. `*` `trial_job` and `never_ran` are 0-row exclusion hazards (`possible = 0`, `rows_spurious = 0`): both were 100% handled, and the grader flags `handled: false` solely because `possible = 0`.

---

### What Went Wrong & Root Causes

All `2,748` wrong cells reduce to **4 direct bugs in `solution.sql`**, plus cascade/co-occurrence effects on overlapping hazards.

#### 1. `run_suffix` — Run 2 of a job keyed with `-2` (`56.0%` survived, `453` records, `handled: false`)
- **Hidden data pattern:** When a job returns to a machine for a second run (after a rush order, press breakdown, or cavity block-off), some operator panels append a run suffix such as `J893682-2`. The canonical job identity is still `J893682`.
- **Failure example (`J893682`, field `shots` — got `4,276`, expected `8,327`):**
  ```text
  M-002  job=J893682    counter=582   read_at=2026-11-08T01:08:00Z
  M-002  job=J893682    counter=835   read_at=2026-11-08T01:50:00Z
  M-002  job=J893682-2  counter=858   read_at=2026-11-08T04:39:00Z
  M-002  job=J893682-2  counter=1028  read_at=2026-11-08T05:08:00Z
  M-002  job=J893682-2  counter=1809  read_at=2026-11-08T07:08:00Z
  ```
- **Root cause in `solution.sql`:** In `shot_counts_history` (`parsed`, lines 175–188), job normalization checks `SUBSTR(j0, 2) NOT GLOB '*[^0-9]*'` and falls through to `ELSE NULL`. Any trailing `-2` fails the digits-only check, silently mapping the entire second run to `job = NULL` so `same_job_intervals` drops all of Run 2's shots and hours.
- **Exact fix:** Strip trailing run suffixes (`-[0-9]+`, `_[0-9]+`, `/[0-9]+`) from the job token before digit validation (while preserving leading `J-123456` separator handling), e.g., in `raw_pre` / `ts_step1`:
  ```sql
  -- Strip trailing run suffix like J893682-2 -> J893682 (only when suffix follows >=5 digits)
  CASE
      WHEN j0 GLOB '*[0-9][0-9][0-9][0-9][0-9]-[0-9]*'
           AND SUBSTR(j0, INSTR(SUBSTR(j0, 4), '-') + 4) NOT GLOB '*[^0-9]*'
          THEN SUBSTR(j0, 1, INSTR(SUBSTR(j0, 4), '-') + 2)
      ELSE j0
  END AS j_base
  ```
  Apply the same stripping in `scrap_tickets_history` (lines 349–361) and `jobs_history` (lines 480–492).

#### 2. `clock_1904` — LabVIEW / 1904-Epoch Timestamps (`85.7%` survived, `1,034` records, `handled: false`)
- **Hidden data pattern:** One contractor's collector logs poll timestamps as seconds since `1904-01-01T00:00:00Z` instead of `1970-01-01T00:00:00Z` — exactly `2,082,844,800` seconds ahead (`3876878940` = `2026-11-07` UTC, not year 2092). Meanwhile, panel job-change events on the same machine arrive as standard ISO-8601 strings.
- **Failure example (`J498111`, field `shots` — got `13,457`, expected `17,867`):**
  ```text
  M-006  job=J498111  counter=11198  read_at=3876878940            <-- 1904 clock (dropped!)
  M-006  job=J498111  counter=14719  read_at=3876886140            <-- 1904 clock (dropped!)
  M-006  job=J498111  counter=15608  read_at=2026-11-07T09:22:00Z  <-- kept
  ... (4 more 1904 polls dropped) ...
  M-006  job=J498111  counter=29065  read_at=2026-11-07T17:34:00Z  <-- kept
  ```
  Only the two ISO reads survived: `29065 - 15608 = 13,457` instead of `29065 - 11198 = 17,867`, and `started_at` shifted forward whenever a job's earliest read was a 1904 poll (`124` wrong `started_at` cells).
- **Root cause in `solution.sql`:** `shot_counts_history` (`parsed`, lines 216–223) parses 10-digit integers `< 1e11` verbatim as Unix seconds (`3876878940`), and `deduped` (line 273) immediately discards them via `AND read_at_epoch BETWEEN 1577836800 AND 1893456000` (`2020-01-01` to `2030-01-01`).
- **Exact fix:** Detect the 1904 epoch band (`[2020..2030] + 2082844800`, i.e., `3660681600` to `3976300800`) inside the numeric branch of `read_at_epoch` (lines 219–223) and subtract `2082844800`:
  ```sql
  WHEN CAST(r0 AS REAL) BETWEEN 3660681600.0 AND 3976300800.0
      THEN CAST(CAST(r0 AS REAL) AS INTEGER) - 2082844800
  ```

#### 3. `scrap_shots` — Scrap Booked in Shots (`82.1%` survived, `572` records, `handled: false`)
- **Hidden data pattern:** Startup purge shots after a mold change are booked on quality tablets with `unit = 'shots'`. One shot equals one part per running cavity (`qty × cavities`).
- **Failure example (`J228486`, field `scrap_parts` — got `289`, expected `365`):**
  ```text
  scrap_tickets:
  job=J228486  qty=19     unit=shots   <-- dropped (19 shots * 4 cavities = 76 missing parts)
  job=J228486  qty=3.471  unit=kg      <-- converted to 289 parts
  ```
- **Root cause in `solution.sql`:** `scrap_tickets_history` (`parsed`, lines 372–379) only maps piece/mass units and coerces `'shots'` to `unit_norm = NULL`, which `job_scrap` (line 737) filters out via `AND t.unit_norm IS NOT NULL`. Additionally, `scrap_tickets_history` did not retain `booked_at` as an epoch timestamp for temporal cavity lookup.
- **Exact fix:**
  1. Parse and store `booked_at_epoch` in `scrap_tickets_history`.
  2. Map `WHEN u0 IN ('shot', 'shots', 'cycle', 'cycles') THEN 'shots'` (and strip `'shots'` / `'shot'` from `q_raw` if embedded).
  3. In `job_scrap`, `LEFT JOIN cav_scd` on `t.job = c.job AND t.booked_at_epoch >= c.valid_from AND t.booked_at_epoch < c.valid_to` (falling back to latest job cavities if `booked_at_epoch` is null) and add:
     ```sql
     WHEN t.unit_norm = 'shots' THEN ROUND(t.qty_val * COALESCE(c.cavities, m.cavities, 0))
     ```

#### 4. `scrap_other_units` — Missing `#` Symbol for Pounds (`92.4%` survived, `741` records, `handled: true` overall)
- **Hidden data pattern:** Plant scales configured in pounds record units as `lb`, `lbs`, or the shorthand `#` (`18.12 #` = `18.12 lb`).
- **Failure example (`J893682`):**
  ```text
  scrap_tickets:
  job=J893682  qty=8      unit=pcs
  job=J893682  qty=2      unit=pcs
  job=J893682  qty=18.12  unit=#   <-- dropped!
  ```
- **Root cause in `solution.sql`:** Line 376 in `scrap_tickets_history` maps `WHEN u0 IN ('lb', 'lbs', 'pound', 'pounds') THEN 'lb'`, omitting `'#'`. Every `#`-unit ticket fell into `ELSE NULL` and was dropped by `job_scrap`, accounting for the remaining `118` `scrap_parts` errors (`690 total - 572 scrap_shots`).
- **Exact fix:** Add `'#'` (and `'#s'`) to the `lb` list at line 376 (and strip trailing `#` in `ts_step` if attached to `qty`):
  ```sql
  WHEN u0 IN ('lb', 'lbs', 'pound', 'pounds', '#') THEN 'lb'
  ```

#### 5. Cascade & Co-Occurrence Effects (Remaining `handled == false` or `< 95%` Hazards)
Every other hazard with `handled == false` or `survived_pct < 95%` was **not** caused by broken logic for that hazard itself, but by overlap with the 4 bugs above (or 0-row exclusion scoring):

- **Direct cascades from `run_suffix` (`handled: false`):**
  - **`cavity_blocked` (`82.0%`), `moved_machine` (`82.6%`), `resumed` (`84.3%`), `across_files` (`91.3%`), `running_count` (`94.5%`):** Pulling a mold to block a cavity, moving a mold to a second press, or resuming after a rush order are the exact operational events that trigger a `-2` run suffix. Every single failure example cited by the grader for these hazards failed on `shots` due to a dropped `-2` run — `J893682-2` (`cavity_blocked`, `across_files`), `J260162-2` (`moved_machine`), and `J901601-2` (`resumed`). Meanwhile, jobs experiencing the same hazards *without* `-2` passed cleanly (`J584841` for `cavity_blocked`, `J236405` for `resumed`, `J276000` for `across_files`), and `shots` wrong (`658`) == `parts_made` wrong (`658`) confirms zero independent cavity-attribution errors.
- **0-record exclusion hazards (`handled: false`, `100.0%` survived):**
  - **`trial_job` and `never_ran`:** `0` spurious rows across all `7,168` emitted jobs proves both exclusions worked with 100% precision.
- **Handled hazards pulled below 95% by baseline ~5.5% co-occurrence drag (`handled: true`, `90.4%–94.8%`):**
  - `controller_restart` (`90.4%`), `keyed_late` (`91.2%`), `signed_wrap` (`91.4%`), `below_zero` (`92.6%`), `missed_polls` (`92.6%`), `scrap_late` (`92.7%`), `late_file` (`93.4%`), `ticket_job_forms` (`93.5%`), `counter_wrap` (`93.6%`), `second_collector` (`93.7%`), `ticket_twice` (`93.9%`), `off_the_list` (`94.6%`), `no_list_that_day` (`94.6%`), `unit_words` (`94.7%`), `scrap_reversed` (`94.7%`), and `scrap_weighed` (`94.8%`).
  - Inspecting their failure examples confirms co-occurrence rather than logic bugs: e.g., `signed_wrap` (`J315595-2`) and `missed_polls` (`J893682-2`) failed on `-2`; `controller_restart` (`J175819`: `214 + 343 + 752 + 803 = 2,112` exact for the visible run, missing `3,209` shots from another dropped run); `late_file` (`J228486`) failed on `scrap_parts` (`unit = 'shots'`); `ticket_job_forms` (`J262928`), `unit_words` (`J545246`), `scrap_reversed` (`J766978`), and `scrap_late` (`J262928`) failed on `shots`, not `scrap_parts`.

---

### What Worked Well

- **100% Key & Dimension Capture (`off_the_list`, `no_list_that_day`, `trial_job`, `never_ran`):** The `"0 6,18 * * *"` schedule captured Day 0's 662 `jobs` rows before overwrite, yielding `28,683 / 28,683` snapshot rows (`100%` of `job` and `part` exact). On `2026-11-12`, when `jobs` never arrived, `wait_jobs` (`soft_fail: true`) + `trigger_rule: none_failed` kept the entire DAG green without data loss.
- **16-Bit Counter Arithmetic & Restart Disambiguation (`counter_wrap`, `below_zero`, `signed_wrap`, `controller_restart`, `missed_polls`):** Converting signed int16 negatives via `+65536` unified both collector types into one unsigned ring, `quality_ok = 1` filtered dead polls before `LAG()`, and empirical rate-bounded rollover detection cleanly separated 65,536 rollovers from power-loss resets (`J212648`, `J418542`, `J310442`).
- **Incremental History & Late-Correction Semantics (`keyed_late`, `late_file`, `second_collector`, `ticket_twice`, `scrap_late`):** Upserting `shot_counts_history` on `(machine, read_at_epoch)` ordered by `loaded_epoch DESC, batch_id DESC` simultaneously collapsed dual-collector aliases (`M-1` → `M-001`) and let next-day shift-lead corrections overwrite stale `job = NULL` reads (`J220567`).
- **Zero-Error Temporal Cavity SCD (`cavity_blocked`):** Building an SCD Type 2 validity table (`cav_scd`) from `jobs_history` produced zero independent `parts_made` errors across all 7,168 jobs (`J584841`: `8 → 7` cavities).
- **Input Hygiene (`panel_digits` `96.4%`, `time_forms` `95.0%`, `unit_words`, `scrap_reversed`, `scrap_weighed`):** Numeric-pad job IDs, mixed Unix/ISO timestamps, `ea`/`pc`/`lb`/`lbs`/`g` units, and negative scrap reversals were all cleanly normalized.

---

## 5. Key Takeaways

1. **Extract canonical entity stems instead of rejecting unexpected suffixes.** Checking `SUBSTR(j0, 2) NOT GLOB '*[^0-9]*'` silently turned every `J######-2` resumed run into `NULL` and cost `~1,360` cells across 6 overlapping hazards. Always strip or ignore trailing run/revision suffixes (`-2`, `_2`, `/2`) once the core `J\d{6}` identifier is matched.
2. **Audit alternative numeric epochs before discarding "out-of-range" timestamps.** Industrial and lab-automation hardware frequently emits non-Unix numeric epochs (LabVIEW/HFS+ `1904-01-01` = Unix `+ 2,082,844,800s`, Windows FILETIME `1601`, GPS `1980`, Excel serial dates). A blind `2020–2030` filter silently dropped 1904-clock polls; explicitly check known epoch offsets before dropping rows.
3. **Treat measurement units as an open domain vocabulary and preserve event timestamps in staging.** Domain units like `shots` (requiring a temporal cavity join) and shorthand symbols like `#` (pounds) are easy to miss when only modeling generic SI/imperial names. Always retain event timestamps (`booked_at_epoch`) in incremental history tables so downstream marts can perform temporal joins without re-architecting staging.
4. **Align schedule cadence to the shortest snapshot retention window — then trim wasted work.** Running `jobs_history` at `18:00 UTC` saved Day 0's ephemeral snapshot (`662` rows) that a standard `06:00 UTC` nightly DAG would have lost forever. To improve work efficiency (`1.6x median`), pair a one-time Day-0 capture (or skip no-op `jobs_history` merges via a lightweight max-`_loaded_at` check) and avoid recomputing the full `job_output` mart on runs where nothing downstream consumes intermediate days.
5. **Cross-check per-field error counts to separate root causes from co-occurrence cascades.** Comparing `shots` wrong (`658`) vs. `parts_made` wrong (`658`) vs. `run_hours` wrong (`618`) vs. `scrap_parts` wrong (`690`) immediately proved that `cavity_blocked` (`82.0%`), `moved_machine` (`82.6%`), and `resumed` (`84.3%`) were cascade casualties of `run_suffix` and `clock_1904` — keeping remediation focused on the exact four fixes that unlock a near-`1.0000` score.

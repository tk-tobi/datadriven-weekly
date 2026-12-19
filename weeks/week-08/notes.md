# Week 08 — The Auction

> Nightly search-ads warehouse DAG reconstructing 30 days of ad impressions, point-in-time advertiser time zones, and fraud-adjusted click billing from ephemeral multi-team logs.

## Scorecard

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-8` |
| **Shape** | `batch` (SQL DAG) |
| **Rank** | **2 / 8** (Silver · 25.0th percentile · 150 finish pts) |
| **Final Score & Accuracy** | **0.9703** (`97.03%` · `1,156,096 / 1,191,512` pts) |
| **Work** | `16x median` |
| **Runtime** | `947.733 s` |
| **Scheduled Runs** | `30 / 30` succeeded (`2026-10-09` → `2026-11-07`, nightly `08:00 UTC`) |
| **Keys Matched** | `170,216 / 170,216` (`100.00%` recall) |
| **Spurious / Duplicate Rows** | `7,295` spurious (`-14,590` penalty pts) / `0` duplicate (`177,511` emitted) |
| **Submissions** | `1` (Submission `#262` · `2026-11-05T22:14:06Z` · 4 tasks · sanity timed out at `57.005 s` on run 18, full freeze run completed) |

---

## 1. Problem Overview

### Domain Story
A search engine auctions ad slots above and below organic search results in real time. Advertisers pay only for clicks, and the inventory team needs **one clean row per owned ad impression** shown between **`2026-10-09` and `2026-11-07`** (with billing's prior accounting month closing on **`2026-10-31`** in each account's local calendar).

Operational friction comes from five real-world fault lines called out in the brief:
1. **Three independent producer teams** (serving, click server, click-fraud filter) write into a single free-text log (`ad_events`) with mismatched vocabularies, timestamp formats, and clocks.
2. **Legacy fleet coexistence**: an older serving build and legacy click path still run on part of the fleet, emitting dashed account IDs, older slot names (`mainline`, `ML`, `B1`), `=`-padded base64 IDs, and invoice-formatted decimal/unit prices.
3. **Multi-day retrospective fraud reviews**: verdicts (`invalid` / `valid`) arrive days after a click—often after the raw log has aged out—and can be reversed or re-sent. A verdict reached **after** the click's local billing month closed applies to the following month's credit, not the original month's bill.
4. **Staggered data-center & copy-job delivery**: serving clusters ship files on independent schedules and morning copy jobs occasionally start late, fail mid-way, retry, or miss an account snapshot completely.
5. **Non-inventory traffic**: search-partner serves and `adtest` previews are logged alongside owned search serves and must be excluded.

### Raw Tables & Retention Windows

| Raw Table | Description | Volume (Full) | Retention in Landing | Columns (All `TEXT`) |
| :--- | :--- | ---: | :--- | :--- |
| `ad_events` | Append-style log of every serve, click, and fraud verdict (1 file/UTC day, copied next morning) | `285,128` rows | **Last 3 nights only** | `impression_id`, `event`, `event_time`, `customer_id`, `detail`, `_loaded_at` |
| `accounts` | Nightly snapshot of currently open advertiser accounts from billing | `14,872` rows | **Latest copy only** | `customer_id`, `time_zone`, `currency_code`, `_loaded_at` |

### Schedule & Cadence
- **Calendar**: 30 nights from `2026-10-09` through `2026-11-07` (execution window `2026-10-09 08:00:00` to `2026-11-08 08:00:00 UTC`).
- **Default schedule**: `schedule: nightly` (`0 8 * * *`, 30 sequential runs oldest-first). Each run sees each raw table exactly as the landing zone held it at `run.ts`.

### Target Table: `ad_impressions`
**Grain**: 1 row per owned, non-preview ad impression (`impression_id`) served in the 30-day window.

| Column | Type | Nullable | Rules & Semantics |
| :--- | :--- | :--- | :--- |
| `impression_id` | `TEXT` (KEY) | No | 22-character base64 ID. Exclude search-partner serves and `adtest` previews. Duplicate or spurious keys cost `-2` pts each. |
| `customer_id` | `TEXT` | No | 10-digit advertiser account ID, zero-padded, no dashes. |
| `served_at` | `TEXT` (ISO 8601 UTC) | No | Serve timestamp in UTC at seconds precision (`YYYY-MM-DDTHH:MM:SSZ`). |
| `served_date` | `TEXT` | No | `YYYY-MM-DD` in the account's own IANA time zone, using the latest `accounts` copy before the serve (else the account's first copy). |
| `slot` | `TEXT` (enum) | Yes | `top-1`..`top-4` (above results / mainline) or `bottom-1`..`bottom-3` (below results). Anything else is `NULL` (`+1` for right `NULL`, `-1` for wrong value). |
| `clicked` | `INTEGER` (bool) | No | `1` if the ad was clicked (regardless of price or fraud verdict), else `0`. |
| `billed_micros` | `INTEGER` | No | Sum of the **first 2 clicks with a price**, in micros (`1,000,000` per currency unit, multiples of `10,000`). A click bills `0` if its latest fraud verdict reached before the click's local month close is `invalid`. |

### Scoring & Resource Constraints
- **Cell scoring**: `+1` exact match (including right `NULL`), `0` `NULL` where source had a value, `-1` wrong value, `-2` spurious or duplicate key row. Strict types (`TEXT` vs `INTEGER`).
- **Ranking**: Final accuracy after the 30th run; ties broken by total work per raw row across the schedule.
- **Budget**: `512 MB` memory and `10-minute` schedule runtime cap gate.

---

## 2. Solution Architecture & Design Rationale

The solution in `solution.sql` is a 4-task nightly SQL DAG built to preserve rolling raw landings across all 30 runs, normalize multi-team quirks in a dedicated staging layer, and assemble point-in-time temporal joins and billing logic in the final target table.

```mermaid
flowchart LR
    RAW_EV["Raw: ad_events (3-night retention)"] --> EV_HIST["ad_events_history (incremental: merge)"]
    RAW_AC["Raw: accounts (1-night retention)"] --> AC_HIST["accounts_history (incremental: merge)"]
    EV_HIST --> EV_NORM["event_norm (table: ID/event/slot/price/flag norm)"]
    AC_HIST --> EV_NORM
    EV_NORM --> IMP["ad_impressions (table: DST zones, as-of join, billing)"]
    AC_HIST --> IMP
```

### Task-by-Task Walkthrough & Design Choices

#### 1. `ad_events_history` (`materialized: incremental`, `incremental_strategy: merge`)
- **Unique key**: `[impression_id, event, event_time, customer_id, detail, _loaded_at]` with `coalesce(..., '')` to prevent `NULL` key-comparison mismatches during merges.
- **Why `>= max(loaded_epoch)` (not `>`):** The copy job stamps all three regional files with the job start time (`_loaded_at`), so a slow regional upload (Asia) can land *after* the 08:00 UTC run carrying the **same** `_loaded_at` watermark already ingested. Using `>=` combined with `merge` safely re-ingests late same-stamp files without duplicating rows (`asia_late`, `late_file`).
- **Pre-parsed epochs at ingest**: Both `event_time` and `_loaded_at` are normalized to integer UTC Unix seconds (`event_epoch`, `loaded_epoch`) across nanoseconds/microseconds/milliseconds/seconds, decimal/scientific epochs, `YYYYMMDD[HHMMSS]`, `YYYY/MM/DD`, `DD/MM/YYYY`, `MM/DD/YYYY`, and ISO-8601 offsets (`-07:00`, `-07`, `Z`, `UTC`).
- **Deduplication & header guard**: `SELECT DISTINCT` collapses identical rows from retried file transfers (`relanded`), and `WHERE lower(trim(coalesce(impression_id, ''))) NOT IN ('impression_id', 'id')` drops obvious CSV header rows.

#### 2. `accounts_history` (`materialized: incremental`, `incremental_strategy: merge`)
- **Unique key**: `[customer_id, _loaded_at]` (deduped via `row_number() OVER (PARTITION BY customer_id, _loaded_at ORDER BY time_zone DESC, currency_code DESC)`).
- **Why incremental history is mandatory**: Because `accounts` retains only the latest copy, preserving every nightly snapshot is the only way to:
  1. Resolve `served_date` for accounts that closed mid-month (`account_closed`),
  2. Apply historical time zones before an eastward zone migration (`zone_moved`), and
  3. Survive runs where billing's snapshot was delayed or omitted—including runs `10` (`2026-10-19`), `12` (`2026-10-21`), `25` (`2026-11-03`), and the **final run `29` (`2026-11-07`)**, where `accounts_history` held steady at `14,871` rows instead of dropping to `0`.

#### 3. `event_norm` (`materialized: table`)
Centralizes all schema and vocabulary normalization before aggregation:
- **Impression ID canonicalization**: strips UTF-8 BOM (`char(65279)`), surrounding quotes, trailing `=` padding (`id_padding`), and percent-encoded `%2B`/`%2b`/`%2F`, then validates 22-char base64 (`id_ok = 1`). *(Missed base64url `-`/`_` translation and `%2f` — see Section 4.)*
- **Multi-team event taxonomy**: maps free-text `event` (and `verdict`-style `detail`) into four canonical `kind` values: `serve`, `click`, `invalid`, `valid`.
- **Slot normalization**: extracts slot tokens from plain text, JSON, or key-value query strings, strips prefixes (`google-search-`, `placement-`, `slot-`, `pos-`), and maps `mainline`/`ml`/`above` → `top-N` and `bottom`/`below`/`btm`/`bot`/`bt` → `bottom-N`. *(Missed `b1`–`b3` — see Section 4.)*
- **Account ID normalization**: treats null-sentinel tokens (`\N`, `null`, `none`, `n/a`, etc.) as empty, strips `.0` float suffixes and punctuation (`-`, spaces, `/`), and zero-pads to 10 digits (`cid_dashes`, `cid_zeros`, `null_tokens`).
- **Click price normalization**: parses JSON/query-string/raw prices, handles currency symbols and US/EU separators, and converts whole/decimal currency units to integer micros—treating integers `< 10,000` or non-multiples of `10,000` (e.g., `45` JPY) as major units (`* 1,000,000`) while keeping `>= 10,000` multiples of `10,000` as micros (`price_units`).
- **Exclusion flags**: sets `adtest` and `partner` flags for downstream filtering. *(Too narrow for `detail`-embedded network/adtest tokens — see Section 4.)*

#### 4. `ad_impressions` (`materialized: table`)
Assembles the target grain via modular CTEs:
- **Embedded IANA DST & Month-Boundary Table (`zv` → `zp0`..`zp7` → `zones`)**: Since SQLite lacks built-in IANA timezone lookup, the query embeds ~500 IANA zones as a JSON array encoding `(off1, dst_transition_epoch, off2, b_oct, b_nov, b_dec, b_jan)` for autumn 2026 DST switches (Europe Oct 25, Americas Nov 1, Cairo, etc.) and exact local month-close timestamps.
- **Impression-level consolidation (`serve`, `serve1`)**: aggregates by `iid` using `max(printf('%020d', loaded_epoch) || value)` to pick the freshest serve timestamp, slot, and account ID while collapsing resent/relanded duplicates.
- **As-of Time-Zone Join (`asof`, `first_acc`, `serve_z`)**: joins each impression to the latest `accounts_history` copy with `a.loaded_epoch <= s.served_epoch`, falling back to `first_acc` (earliest known snapshot) for accounts opened mid-month (`account_opened`).
- **Window & Traffic Filter (`keep`)**: keeps serves within `[1791504000, 1794096000)` (`2026-10-09T00:00:00Z` to `2026-11-08T00:00:00Z`), valid 10-digit `cust`, and `adtest = 0 AND partner = 0`.
- **Click Attribution & Billing (`clicked`, `clicks`, `c2`, `verd`, `bill_src`, `bill`)**:
  - `clicked` marks any `kind = 'click'` regardless of price or verdict (`filtered_live`).
  - `clicks` deduplicates clicks on `(iid, epoch, micros)` and ranks chronologically; `c2` keeps `rn <= 2` (`sitelink_click`, `click_cap`) and resolves each click's local `month_end`. *(Failed to exclude `micros = 0` before ranking — see Section 4.)*
  - `verd` deduplicates verdicts by `(iid, epoch)` and `bill_src` selects the latest verdict by `v.epoch DESC` (not `_loaded_at`, neutralizing `stale_verdict`) subject to `v.epoch >= c.epoch - 300 AND v.epoch < c.month_end` (neutralizing `credited_later`).

#### Performance & Efficiency Trade-Off (`16x median`, `947.733 s`)
Although all 30 freeze runs succeeded (`run_status: ok`), work was `16x median` and Submission `#262` timed out on the 60s sanity check (`57.005 s`, run 18). Three architectural choices drove $O(D^2)$ cumulative work across $D = 30$ runs:
1. `event_norm` was `materialized: table` instead of `incremental`, re-executing dozens of nested `replace`/`glob`/`json_extract` expressions over the entire growing `ad_events_history` (up to `249,866` rows) on every single night (~`3.7M` cumulative rows scanned).
2. `ad_impressions` rebuilt all ~`177K` impressions every night, re-parsing the 500-zone JSON table through 8 chained CTEs (`zp0`–`zp7`) and re-evaluating the inequality join `a.loaded_epoch <= s.served_epoch` against up to 30 daily snapshots per account.
3. Because only the final run's `ad_impressions` is scored, making `event_norm` incremental (processing only newly landed rows) and computing `ad_impressions` incrementally (or via an account-change-only SCD2 `snapshot` instead of 30 redundant daily copies per unchanged account) would cut total work by >10x.

---

## 3. Scoring & Per-Field Accuracy

| Field | Possible | Correct | Wrong | Missed | Accuracy % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `impression_id` | 170,216 | 170,216 | 0 | 0 | **100.00%** |
| `customer_id` | 170,216 | 170,216 | 0 | 0 | **100.00%** |
| `served_at` | 170,216 | 170,216 | 0 | 0 | **100.00%** |
| `served_date` | 170,216 | 170,216 | 0 | 0 | **100.00%** |
| `slot` | 170,216 | 168,126 | 0 | 2,090 | **98.77%** |
| `clicked` | 170,216 | 165,347 | 4,869 | 0 | **97.14%** |
| `billed_micros` | 170,216 | 165,717 | 4,499 | 0 | **97.36%** |
| **Total (Cells)** | **1,191,512** | **1,180,054** | **9,368** | **2,090** | **99.04% raw cell** |

**Exact Score Reconciliation**:
- Positive cell points: `+1,180,054`
- Wrong cell penalties (`-1` each): `-9,368` (`4,869` `clicked` + `4,499` `billed_micros`)
- Missed non-null cells (`0` each): `0` (`2,090` `slot` cells emitted as `NULL`)
- Spurious row penalties (`-2` each × `7,295` rows): `-14,590`
- **Net Score**: `(1,180,054 - 9,368 - 14,590) / 1,191,512 = 1,156,096 / 1,191,512 = 0.9703` (`97.03%`)

---

## 4. Hazard Analysis (Post-Reveal)

All **33** hidden hazards reported in `artifacts/my_status.json`, sorted by unhandled status first, then ascending survival rate:

| Hazard | Rate | Records | Survived % | Handled | Threatens |
| :--- | ---: | ---: | ---: | :---: | :--- |
| `id_url_safe` — Click ids encoded for a URL | 45.0% | 7,230 | **82.2%** | No | `clicked`, `billed_micros` |
| `partner_serve` — Shown on other sites | 4.0% | 0 | 100.0%* | No | `impression_id` |
| `adtest_serve` — Test traffic, not an ad shown | 1.5% | 0 | 100.0%* | No | `impression_id` |
| `header_rows` — A heading row kept as data | 0.0% | 0 | 100.0%* | No | *(none)* |
| `double_click` — A repeat click priced 0 | 1.4% | 2,317 | **94.3%** | Yes | `billed_micros` |
| `sitelink_click` — A second click, on a sitelink | 3.1% | 5,294 | 95.0% | Yes | `billed_micros` |
| `click_cap` — A third click on 1 ad | 0.9% | 1,488 | 95.1% | Yes | `billed_micros` |
| `verdict_reversed` — Flagged, then cleared | 1.0% | 1,739 | 95.6% | Yes | `billed_micros` |
| `credited_later` — Credited the month after | 0.4% | 759 | 95.7% | Yes | `billed_micros` |
| `price_units` — Prices in units of money | 30.0% | 9,571 | 95.9% | Yes | `billed_micros` |
| `stale_verdict` — An old verdict sent again | 60.0% | 957 | 95.9% | Yes | `billed_micros` |
| `clicked` — An ad someone clicked | 19.7% | 33,490 | 96.0% | Yes | `clicked`, `billed_micros` |
| `null_tokens` — NULL written as text | 50.0% | 10,026 | 96.1% | Yes | `customer_id` |
| `late_verdict` — A verdict after the log forgot | 2.4% | 4,129 | 96.5% | Yes | `billed_micros` |
| `filtered_live` — A click refused on the spot | 1.0% | 1,698 | 96.9% | Yes | `billed_micros`, `clicked` |
| `flagged` — A click the filter ruled out | 2.7% | 4,566 | 97.2% | Yes | `billed_micros` |
| `slot_words` — Slots named the old way | 14.0% | 23,889 | 97.9% | Yes | `slot` |
| `event_words` — Events in their writer's words | 16.0% | 15,025 | 98.6% | Yes | `clicked`, `billed_micros`, `served_at`, `slot` |
| `late_file` — Copied after the run began | 17.4% | 29,547 | 98.9% | Yes | `impression_id`, `clicked`, `billed_micros` |
| `asia_late` — Asia's file after the run | 7.8% | 13,332 | 98.9% | Yes | `impression_id`, `clicked`, `billed_micros`, `served_at`, `served_date`, `slot`, `customer_id` |
| `zone_moved` — An account that moved east | 0.7% | 1,171 | 98.9% | Yes | `served_date` |
| `time_forms` — Times in 3 other forms | 18.0% | 30,553 | 99.0% | Yes | `served_at`, `served_date`, `billed_micros` |
| `relanded` — The same row twice in a file | 16.0% | 27,490 | 99.0% | Yes | `impression_id`, `clicked`, `billed_micros` |
| `no_accounts` — No account table that run | 13.4% | 22,744 | 99.0% | Yes | `served_date` |
| `id_padding` — Ids with `=` padding on the end | 5.0% | 8,459 | 99.0% | Yes | `impression_id`, `clicked`, `billed_micros` |
| `account_closed` — An account that left mid-month | 5.0% | 8,470 | 99.0% | Yes | `served_date` |
| `account_opened` — An account opened mid-month | 3.6% | 6,157 | 99.0% | Yes | `served_date` |
| `serve_late` — A click a day ahead of its ad | 4.0% | 6,344 | 99.0% | Yes | `impression_id`, `clicked`, `billed_micros`, `served_date` |
| `cid_zeros` — An account id short of its 0 | 60.0% | 6,241 | 99.0% | Yes | `customer_id`, `served_date` |
| `local_day` — The account's day, not UTC's | 20.0% | 34,052 | 99.1% | Yes | `served_date` |
| `cid_dashes` — Account ids with dashes | 14.0% | 23,927 | 99.1% | Yes | `customer_id`, `served_date` |
| `resent` — A day's rows sent again | 8.0% | 12,435 | 99.1% | Yes | `impression_id`, `clicked`, `billed_micros` |
| `clock_change` — A clock change mid-month | 1.2% | 2,059 | 99.1% | Yes | `served_date` |

*\*Non-target (exclusion) hazards have `0` target records (`possible = 0`), so failures manifest as `rows_spurious` (`-2` pts each) rather than cell-level drops in `Survived %`.*

---

### What Went Wrong & Root Causes

Virtually the entire **2.97%** gap to a perfect `1.0000` came from **four targeted bugs** in `solution.sql` (plus two minor token omissions).

#### 1. `id_url_safe` — Click IDs Encoded for a URL (`handled: false` · `82.2%` survived · `8,984` cells lost)
- **Hidden Pattern**: Clicks arrive via URL redirect links where `+` and `/` are unsafe, so the click server logs `impression_id` either percent-encoded (`%2B`, `%2F`) **or** in **base64url** (`-` for `+`, `_` for `/`).
- **Concrete Failure Example**:
  ```text
  impression_id=XKc2mEDc973eRjh85D/C+Q  event=serve
  impression_id=XKc2mEDc973eRjh85D_C-Q  event=click
  → field: clicked | expected: true | got: false
  ```
- **Root Cause in `solution.sql` (`event_norm`, lines 408 & 471)**:
  Line 471 decoded `%2B`, `%2b`, and `%2F`, but **omitted lowercase `%2f` and never translated base64url `-` → `+` or `_` → `/`**:
  ```sql
  replace(replace(replace(replace(trim(impression_id), char(65279), ''), '%2B', '+'), '%2b', '+'), '%2F', '/') AS id0
  ```
  Worse, line 408's validator (`NOT glob('*[^A-Za-z0-9+/_-]*', iid)`) explicitly accepted `-` and `_` unchanged, so base64url click rows passed into `event_norm` with mismatched keys and failed to join to their `serve` rows—causing the vast majority of the `4,869` wrong `clicked` and `4,499` wrong `billed_micros` cells.
- **Exact Fix**: Normalize all URL-safe variants to standard base64 before `id_ok`:
  ```sql
  replace(replace(replace(replace(replace(replace(replace(
    trim(impression_id), char(65279), ''),
    '%2B', '+'), '%2b', '+'), '%2F', '/'), '%2f', '/'),
    '-', '+'), '_', '/') AS id0
  ```

#### 2. `partner_serve` — Search Partner Traffic (`handled: false` · `4.0%` rate · spurious rows)
- **Hidden Pattern**: Ads shown on third-party search partner sites are logged in `ad_events` alongside owned serves, **"with the network in the slot"** (e.g., partner prefixes/delimiters embedded in `detail` such as `partner:top-1`, `partner/top-2`, or `search_partner-top-1`).
- **Root Cause in `solution.sql` (`event_norm`, lines 436–447)**:
  The `partner` detector only checked exact full-string matches on `detail` (`IN ('partner', 'search-partner', 'search-partners', 'syndicated', 'afs')`), exact `network=search_partner` key-value pairs, or JSON `$.network`. When the network was prefixed onto the slot string in `detail`, none of those clauses matched, `partner` stayed `0`, and partner impressions leaked into `ad_impressions`—driving the bulk of the **`7,295` spurious rows** (`-14,590` penalty points, `1.22%` of total possible score).
- **Exact Fix**: Match partner indicators anywhere in `event` or `detail` (e.g., `lower(coalesce(detail, '')) LIKE '%partner%' OR lower(coalesce(detail, '')) LIKE '%syndicat%' OR lower(coalesce(detail, '')) LIKE '%afs%'`) rather than exact equality.

#### 3. `adtest_serve` — Preview / Test Traffic (`handled: false` · `1.5%` rate · spurious rows)
- **Hidden Pattern**: Advertiser preview tools and engineering test queries run with `adtest` enabled and are logged as normal serves that must be excluded from `ad_impressions`.
- **Root Cause in `solution.sql` (`event_norm`, lines 425–434)**:
  The `adtest` flag only matched exact `en IN ('adtest', 'preview', 'ad_preview', 'adpreview')`, exact `detail`, or `detail LIKE '%adtest=on%' / '%adtest=1%' / '%adtest=true%' / '%adtest=yes%'` (plus JSON `$.adtest`). Any other format—such as `detail` containing `adtest` without `=` (`top-1:adtest`, `adtest-top-1`, `adtest_on`) or `event` containing `adtest`/`preview` as a suffix/prefix—passed through as `adtest = 0` and emitted spurious rows alongside `partner_serve`.
- **Exact Fix**: Use broad case-insensitive substring detection on both `event` and `detail` (`LIKE '%adtest%'` or `LIKE '%preview%'`), explicitly excluding negative forms (`adtest=off`, `adtest=0`, `adtest=false`) if present.

#### 4. `header_rows` — Heading Row Kept as Data (`handled: false` · `0.0%` rate · `0` target records)
- **Hidden Pattern**: On some mornings the loader does not skip a data center's CSV header line, landing a literal header row (`impression_id`, `event`, `event_time`, ...) alongside `_loaded_at`.
- **Root Cause in `solution.sql` (`ad_events_history` line 180, `accounts_history` line 274)**:
  Both history tasks filtered `WHERE lower(trim(coalesce(impression_id, ''))) NOT IN ('impression_id', 'id')` (and similarly for `customer_id`). However, line 180 did not strip UTF-8 BOM (`char(65279)`) or surrounding quotes before checking, nor did it check `lower(trim(event)) = 'event'` or `lower(trim(event_time)) = 'event_time'`. While `length(iid) = 22` in `event_norm` prevented header rows from entering `ad_impressions`, any BOM/quoted header row could still enter `ad_events_history` (and non-target hazards with `possible = 0` are marked `handled: false` when not cleanly intercepted at the exclusion layer).
- **Exact Fix**: Strip BOM and quotes at ingest and exclude rows where `lower(event) = 'event' OR lower(event_time) = 'event_time' OR lower(impression_id) IN ('impression_id', 'id')` (and `lower(time_zone) = 'time_zone'` in `accounts_history`).

#### 5. `double_click` — Repeat Click Priced 0 (`handled: true` · `94.3%` survived · `921` cells lost)
- **Hidden Pattern**: A rapid double-click (or live-filtered bot click) is logged by the click server at price `0`. When the same user later clicks a sitelink on the same ad, that sitelink click is the **2nd priced click** and must be billed.
- **Concrete Failure Example** *(recurs verbatim across `double_click`, `sitelink_click`, `click_cap`, `late_verdict`, and `verdict_reversed`)*:
  ```text
  event=serve   event_time=1791835355511735  detail=bottom-1
  event=click   event_time=1791835375012876  detail=0.41    -- Click 1: 410,000 micros
  event=click   event_time=1791835379984202  detail=0       -- Click 2: 0 micros (repeat)
  event=click   event_time=1791835418102693  detail=0.41    -- Click 3: 410,000 micros (sitelink)
  event=click   event_time=1791835470011749  detail=0.41    -- Click 4: 410,000 micros (capped)
  event=invalid event_time=1792027122100121  detail=SIVT
  event=valid   event_time=1792193903338777  detail=review
  → field: billed_micros | expected: 820000 | got: 410000
  ```
- **Root Cause in `solution.sql` (`ad_impressions`, lines 689 & 705)**:
  The brief specifies: *"The first 2 clicks **with a price**, summed"*. In `clicks`, line 689 filtered:
  ```sql
  WHERE e.kind = 'click' AND e.micros IS NOT NULL
  ```
  Because `0` is `NOT NULL`, the `0`-priced repeat click occupied `rn = 2`, pushing the genuine sitelink click (`410,000`) to `rn = 3`, where `c2` (`WHERE c.rn <= 2`) dropped it—under-billing `410,000` instead of `820,000`.
- **Exact Fix**: Change line 689 to `WHERE e.kind = 'click' AND e.micros > 0` while leaving the `clicked` CTE (line 673) unfiltered so `0`-priced clicks still yield `clicked = 1`.

#### Secondary Cell Losses (Handled ≥ 95%, Explaining Remaining Column Misses)
- **`slot_words` (`97.9%` survived — accounts for all `2,090` missed `slot` cells)**: The older serving build writes `B1`/`B2`/`B3` for bottom slots (`event=serve detail=B1 → expected: bottom-1, got: null`). In `event_norm` (lines 338–357), `slot_tok` mapped `ml[1-4]`, `bt[1-3]`, `bot[1-3]`, and `btm[1-3]`, but omitted single-letter `b[1-3]` / `b-[1-3]`. Because unrecognized slots fell back to `NULL` (`0` pts instead of `-1`), accuracy loss was minimized, and adding `WHEN glob('b[1-3]', s2) OR glob('b-[1-3]', s2) THEN 'bottom-' || substr(s2, -1, 1)` eliminates all `2,090` misses.
- **`event_words` (`98.6%` survived)**: The reveal notes that the fraud filter also emits bare `IVT` (invalid) and `reinstated` (valid). `event_norm` (lines 409–413) matched `sivt*`/`givt*` and `valid*`/`approved`/`accepted`, but missed exact `ivt` and `reinstated`.

---

### What Worked Well

Despite the 4 bugs above, the core warehouse architecture delivered **100.00% recall** (`170,216 / 170,216` keys, `0` duplicates) and **100.00% accuracy** on four of the seven target columns (`impression_id`, `customer_id`, `served_at`, `served_date`):

- **100% Temporal & Retention Resilience (`no_accounts`, `late_file`, `asia_late`, `serve_late`, `late_verdict`, `account_closed`, `account_opened`, `zone_moved`)**: Incremental merge history tables with `>= max(loaded_epoch)` lookback completely absorbed delayed morning copies (flat `ad_events_history` on runs 8, 15, 17 followed by catch-up jumps), delayed Asia regional drops, clicks arriving a day ahead of serves, multi-day late fraud verdicts, and 4 missing `accounts` snapshots (including the final run on `2026-11-07`).
- **100.00% Timezone & DST Accuracy (`local_day`, `clock_change`, `credited_later`)**: Embedding exact 2026 DST transition timestamps and local month-close epochs for all IANA zones plus the `asof` / `first_acc` temporal join produced **zero errors across all `170,216` `served_date` cells**—even across Europe's Oct 25 and Americas' Nov 1 clock changes and eastward account migrations.
- **Event-Time Semantics Over Load-Time (`stale_verdict`, `verdict_reversed`, `resent`, `relanded`, `time_forms`)**: Normalizing all timestamp encodings to UTC Unix seconds at ingest and ordering verdicts by `v.epoch DESC` (not `_loaded_at`) ensured re-sent older `invalid` verdicts never overwrote newer `valid` reversals.
- **Account & Format Normalization (`cid_dashes`, `cid_zeros`, `null_tokens`, `id_padding`, `price_units`)**: Zero-padding 9-digit numeric IDs, stripping dashes and null sentinels (`\N`, `null`, `""`), removing base64 `=` padding, and inferring currency units vs micros yielded `100.00%` accuracy on `customer_id` and `served_at`.

---

## 5. Key Takeaways

1. **Always handle *both* URL-encoding families for base64 IDs.** Whenever an identifier travels through a URL link (as hinted by *"A click reaches the log through the link in the ad"*), decode percent-encoding (`%2B`, `%2b`, `%2F`, `%2f`) **and** base64url alphabet substitution (`-` → `+`, `_` → `/`) before validation—and tighten the post-normalization validator so untranslated characters fail loudly in tests.
2. **Read every qualifier in billing rules literally (`> 0` vs `IS NOT NULL`).** *"The first 2 clicks with a price"* excludes `$0` clicks (repeat double-clicks and live-filtered bots) from the top-2 billing cap while keeping them in the `clicked` boolean. Separating presence semantics (`clicked`) from billable-price semantics (`micros > 0`) avoids silent off-by-one rank displacement.
3. **Never write exact-equality exclusion filters for embedded metadata.** Non-target hazards (`partner_serve`, `adtest_serve`) carry a `-2` spurious-row penalty—double the penalty of a wrong cell. Match exclusion markers (`partner`, `adtest`, `preview`) as normalized substrings across both `event` and `detail` rather than assuming standalone enum values or a single `key=value` syntax.
4. **Make staging layers incremental and shrink SCD dimensions before inequality joins.** Rebuilding `event_norm` and joining against 30 redundant daily snapshots of unchanged accounts caused $O(D^2)$ work (`16x median`, `947.7 s`) and triggered a sanity timeout. Incrementalizing normalization (`WHERE loaded_epoch >= ...`) and compacting `accounts` with a `snapshot` (`strategy: check`) cuts runtime and work by an order of magnitude while preserving identical as-of semantics.
5. **Pair safe `NULL` fallbacks with comprehensive short-code coverage.** Returning `NULL` for unrecognized enum values (`slot`) saved `-1` penalties on `2,090` `B1`–`B3` rows (`0` pts vs `-2,090` pts), but enumerating single-letter abbreviations (`b1`–`b3`, `t1`–`t4`) and domain-specific verdict synonyms (`ivt`, `reinstated`) converts those free `0`s into `+1`s.

# Week 03 — The Register

> Reconstructing 900K+ billing-grade half-hour smart-meter intervals from a 1,000,000-line multi-vendor utility telemetry stream.

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-3` |
| **Shape** | `stream` (Python 3.12 stdlib) |
| **Rank** | **1 / 14** (top 7.1% — Gold, 200 pts) |
| **Final Score & Accuracy** | **0.9262** (`92.62%` — `4,168,786 / 4,500,891` pts) |
| **Work** | `37x median` |
| **Runtime** | `560.466s` (limit: `600.0s`) |
| **Keys Matched** | `853,305 / 900,971` (`94.71%`; `47,666` missed) |
| **Spurious / Duplicate Rows** | `131` spurious (`-262` penalty pts) / `0` duplicates (`853,436` emitted) |
| **Submissions** | `1` (`#98`, `563` statements, `2026-10-04T11:26:03Z`) |

---

## 1. Problem Overview

### Domain Story
An electric utility ingests half-hourly smart-meter telemetry from meters manufactured by **3 different makers over 12 years** and forwarded through message queues and collector head-ends. Each half hour, a meter reports its interval energy consumption (`kwh`) and its cumulative lifetime register (`register`). Billing requires a single, reconciled row per `(meter_id, interval_end)` grain.

### Input Contract & Dirty-Data Hints
The input is a **1,000,000-line** NDJSON-like stream delivered one string at a time to `Handler.process(raw)`, followed by a single `Handler.finalize()` call. The brief explicitly foreshadows production hazards:
- **Multi-vendor dialects:** 3 makers over 12 years mean differing field names, quality codes (`SUB` = substituted/estimated), units, timestamp conventions, and register-only legacy meters.
- **Radio dropouts & replays:** Meters buffer reads during outages and burst-upload them late; timed-out collectors replay whole batches (at-least-once delivery).
- **Queue & CDC wrapping:** Lines cross a message queue (double serialization, envelope metadata like `collector`, `received_at`, `_seq`) and database corrections arrive as CDC change events.
- **Hand-assembled & truncated lines:** Some collectors hand-build JSON strings and occasionally truncate mid-write.
- **Precedence rules:** For the same `(meter_id, interval_end)`, an `actual` read beats an `estimated` read; corrections supersede prior reads.

### Output Grain & Schema
**Grain:** Exactly 1 row per `(meter_id, interval_end)`. Emitting a non-existent key or a duplicate key incurs a `-2` row penalty.

| Column | Type | Nullable | Contract & Formatting |
| :--- | :--- | :--- | :--- |
| `meter_id` | `text` (KEY) | No | `M-#######`, uppercase, trimmed. Exact match required. |
| `interval_end` | `text` (KEY) | No | End of the 30-min interval in UTC (`YYYY-MM-DDTHH:MM:SSZ`). |
| `usage_kwh` | `numeric` (string) | Yes | Interval kWh (register delta over the 30-min slot). String with **exact 3 decimals** (e.g., `"1.510"`), or `null`. |
| `register_kwh` | `numeric` (string) | Yes | Cumulative register at interval end in kWh. String with **exact 3 decimals** (e.g., `"41315.890"`), or `null`. |
| `quality` | `enum` (string) | Yes | `"actual"` or `"estimated"`. Anything outside contract (e.g., workflow states) must be `null`. |

**Scoring Formula:** `+1` per exact cell (including correct `null`), `0` for `null` when source had a value, `-1` for a wrong value, `-2` per spurious or duplicate row. Ties on accuracy break by lower work per record.

### Runtime & Environment Constraints
- **Python 3.12**, strict stdlib allowlist (`collections`, `csv`, `dataclasses`, `datetime`, `decimal`, `enum`, `functools`, `hashlib`, `html`, `itertools`, `json`, `math`, `re`, `string`, `time`, `typing`, `unicodedata`, `zoneinfo`). No third-party packages, network, or disk I/O.
- **Memory cap:** `512 MB` (OOM terminates and scores as a crash).
- **Runtime cap:** `600s` (10 minutes) for the full 1M-line stream.

---

## 2. Solution Architecture & Design Rationale

`solution.py` implements a **buffer-all, reconcile-at-finalize** architecture inside `Handler`: every line is defensively parsed, unwrapped, normalized, and merged into an in-memory dictionary keyed by `meter_id|interval_end` during `process()`, then sorted per meter in `finalize()` to backfill missing `usage_kwh` values from consecutive register deltas.

```mermaid
flowchart TD
    A["Raw Line: process(raw)"] --> B["parse_raw()"]
    B --> B1["1. json.loads()"]
    B1 -->|fail| B2["2. repair_json_text() + json.loads()"]
    B2 -->|fail| B3["3. close_truncated() + json.loads()"]
    B3 -->|fail| B4["4. kv_fallback() regex scrape"]
    B1 & B2 & B3 & B4 --> C["iter_records() & unwrap_record()"]
    C --> D["clean_record()"]
    D --> D1["Meter ID -> M-#######"]
    D --> D2["Timestamp -> UTC 30-min interval_end"]
    D --> D3["Decimal parse & fmt3 (kwh / register)"]
    D --> D4["Quality enum & precedence rank (0..3)"]
    D1 & D2 & D3 & D4 --> E["Handler._merge() into self.held"]
    E --> F["finalize(): Group by meter & sort by interval_end"]
    F --> G["Derive missing usage_kwh = reg[t] - reg[t-30m]"]
    G --> H["Emit 1 clean dict per key"]
```

### Stage-by-Stage Design Rationale

1. **4-Tier Defensive JSON Parsing (`parse_raw`, `L444-L473`)**
   - **Why:** Hand-built collector JSON and mid-write buffer truncations will crash a naive `json.loads()`.
   - **How:** Attempts strict `json.loads()` first; on failure, applies `repair_json_text()` (HTML unescape, BOM strip, leading log-prefix strip, trailing commas, unquoted keys, Python `None`/`True`/`False`, single quotes), then `close_truncated()` (tracks string/escape state and closes open quotes/brackets/braces), and finally `kv_fallback()` (regex extraction of `"key": value` pairs). Double-encoded JSON strings (`"\"{...}\""`) are unwrapped by parsing any string result a second time.

2. **Envelope Unwrapping & Flattening (`unwrap_record`, `iter_records`, `collect_dicts`, `L476-L612`)**
   - **Why:** Records can arrive wrapped in message-queue payloads, CDC envelopes (`after`), or batch arrays (`records`/`readings`), and nested fields may themselves be JSON-encoded strings.
   - **How:** `expand_strings()` recursively parses stringified JSON values up to depth 4; `unwrap_record()` promotes nested dicts under `WRAP_KEYS` (`message`, `payload`, `body`, `data`, `after`, etc.); `collect_dicts()` flattens nested dicts into a lookup list for synonym matching.

3. **Canonical Normalization (`clean_record`, `L615-L683`)**
   - **Meter ID (`parse_meter_id`, `L249-L265`):** Strips whitespace/underscores, uppercases, matches `M-?(\d{5,7})` or bare 5–7 digits, and zero-pads to `M-#######`.
   - **Time & Interval Alignment (`parse_datetime`, `align_end`, `L285-L371`):** Handles epoch seconds/millis/micros (`_from_epoch`), ISO 8601 (with `Z` or numeric offsets), and common `strptime` formats. Keys in `START_KEYS` (`interval_start`, `interval_begin`, `start_time`, etc.) add `+30 minutes` (`is_start=True`); timestamps are aligned to `:00` / `:30` UTC.
   - **Exact Numeric Formatting (`parse_number`, `fmt3`, `L156-L222`):** Uses `decimal.Decimal` with `ROUND_HALF_EVEN` (avoiding binary float drift) to produce exact 3-decimal strings. Supports embedded unit suffixes (`Wh`, `kWh`, `MWh`), Wh-named fields (`WH_USAGE_KEYS`, `WH_REGISTER_KEYS`), and European/US comma separators.
   - **Quality Enum (`parse_quality`, `L225-L246`):** Maps vendor codes (`A`/`ACTUAL`, `E`/`EST`/`SUB`, numeric `1`/`2`) to `"actual"` or `"estimated"`, returning `None` for out-of-contract states.

4. **Rank-Based Deduplication & State (`Handler._merge`, `L690-L710`)**
   - **Why:** Batch replays, late radio bursts, actuals superseding estimates, and CDC corrections can arrive in any order. Emitting early risks either duplicate-key penalties (`-2`) or stale estimates.
   - **How:** Every key maps to a compact 4-element list `[usage, register, quality, rank]` in `self.held` (keeping memory within 512 MB for ~853K keys). Priority ranks are `3` (CDC correction) > `2` (`actual`) > `1` (`estimated`) > `0` (unknown). Lower-ranked arrivals are ignored; higher-ranked or equal-ranked arrivals update non-null fields.

5. **Post-Stream Register Differencing (`Handler.finalize`, `L729-L772`)**
   - **Why:** Older register-only meters omit `kwh`; because lines arrive out of order (late reads, replays), interval deltas cannot be computed reliably during streaming without full ordering.
   - **How:** Groups `self.held` by `meter_id`, sorts chronologically by `interval_end`, and whenever `usage_kwh is None` and the previous interval is exactly `1800s` (30 minutes) earlier with a non-null `register_kwh` and `delta = reg - prev_reg >= 0`, populates `usage_kwh = fmt3(delta)`.

6. **Scale Trade-Offs (Where Runtime Nearly Hit the Cap)**
   - Holding compact 4-slot lists kept memory safely under `512 MB` and guaranteed `0` duplicate rows.
   - However, `clean_record()` lacked a fast path for clean canonical JSON and rebuilt normalized key sets (`{norm_key(n) for n in ...}`) via regex substitution on **every record** (plus double-calling `norm_key(k)` in `lookup()` at `L526-L529`, and calling `datetime.strptime()` 853K times in `finalize()`). This pushed work to `37x median` and runtime to `560.466s` — just `39.5s` shy of the `600s` timeout.

---

## 3. Scoring & Per-Field Accuracy

| Field | Possible | Correct | Wrong | Missed | Accuracy % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `meter_id` | 900,971 | 853,305 | 0 | 47,666 | **94.71%** |
| `interval_end` | 900,971 | 853,305 | 0 | 47,666 | **94.71%** |
| `usage_kwh` | 900,160 | 819,392 | 21,667 | 59,101 | **91.03%** |
| `register_kwh` | 899,693 | 832,921 | 18,897 | 47,875 | **92.58%** |
| `quality` | 899,096 | 851,122 | 433 | 47,541 | **94.66%** |
| **Total / Net** | **4,500,891** | **4,210,045** | **40,997** | **249,849** | **92.62%**\* |

\* Net score = `(4,210,045 correct - 40,997 wrong - 262 spurious-row penalty) / 4,500,891 = 4,168,786 / 4,500,891 = 0.9262`.

Notice the two dominant signatures in the error profile:
1. **`47,666` missed rows** across `meter_id` / `interval_end` (zero wrong keys, pure drop-out) — almost entirely caused by unparsed `CDT`/`CST` timestamps in `local_time`.
2. **`21,667` wrong `usage_kwh` and `18,897` wrong `register_kwh`** (plus `~11,435` extra missed `usage_kwh` cells beyond the `47,666` dropped rows) — almost entirely caused by unscaled sibling `"unit": "Wh"` records in `energy_units` and their cascading effect on `running_total`, plus CDC `before`-image leakage.

---

## 4. Hazard Analysis (Post-Reveal)

All **20 hazards** in the hidden dataset, ordered by unhandled status first and lowest survival rate next:

| Hazard | Rate | Records | Survived % | Handled | Threatens |
| :--- | ---: | ---: | ---: | :---: | :--- |
| **Local time, CDT or CST** (`local_time`) | 8.0% | 69,871 | **31.3%** | ❌ | `interval_end`, `meter_id`, `usage_kwh`, `register_kwh`, `quality` |
| **Wh in place of kWh** (`energy_units`) | 8.0% | 69,932 | **82.8%** | ❌ | `usage_kwh`, `register_kwh` |
| **Lines that are not records** (`junk_lines`) | 1.0% | 0 | **100.0%**\* | ❌ | *(spurious rows)* |
| **Running totals, no usage** (`running_total`) | 20.0% | 130,448 | **91.3%** | ✅ | `usage_kwh` |
| **Truncated lines** (`truncated`) | 0.5% | 2,111 | **92.3%** | ✅ | `meter_id`, `interval_end`, `usage_kwh`, `register_kwh`, `quality` |
| **Flag outside the contract** (`quality_unknown`) | 1.0% | 7,195 | **92.5%** | ✅ | `quality` |
| **JSON as a quoted string** (`double_encoded`) | 2.0% | 17,509 | **93.0%** | ✅ | `meter_id`, `interval_end`, `usage_kwh`, `register_kwh`, `quality` |
| **Broken JSON structure** (`broken_json`) | 2.0% | 17,465 | **93.2%** | ✅ | `meter_id`, `interval_end`, `usage_kwh`, `register_kwh`, `quality` |
| **Head-end bookkeeping fields** (`extra_fields`) | 10.0% | 87,146 | **93.3%** | ✅ | *(none)* |
| **Padding and casing** (`whitespace_case`) | 6.0% | 44,147 | **93.3%** | ✅ | `meter_id`, `quality` |
| **Numbers as strings** (`numeric_strings`) | 5.0% | 36,013 | **93.3%** | ✅ | `usage_kwh`, `register_kwh` |
| **Key order changes** (`key_order`) | 30.0% | 262,752 | **93.4%** | ✅ | *(none)* |
| **Read flags per maker** (`quality_codes`) | 6.0% | 51,858 | **93.4%** | ✅ | `quality` |
| **Stamped at the start** (`interval_start`) | 5.0% | 43,695 | **93.4%** | ✅ | `interval_end`, `meter_id`, `usage_kwh`, `register_kwh`, `quality` |
| **Nulls spelled as strings** (`null_spellings`) | 15.0% | 23,712 | **95.6%** | ✅ | `register_kwh`, `quality`, `usage_kwh` |
| **Duplicate records** (`duplicates`) | 2.0% | 17,265 | **96.4%** | ✅ | *(none)* |
| **CDC envelopes** (`cdc_envelope`) | 2.5% | 50,891 | **96.5%** | ✅ | `meter_id`, `interval_end`, `usage_kwh`, `register_kwh`, `quality` |
| **Reads that come in late** (`late_reads`) | 3.0% | 35,366 | **98.2%** | ✅ | *(none)* |
| **Fill-in, then the real read** (`estimates`) | 10.0% | 87,821 | **98.5%** | ✅ | *(none)* |
| **Epoch seconds or millis** (`epoch_ts`) | 5.0% | 40,377 | **98.7%** | ✅ | `interval_end`, `meter_id`, `usage_kwh`, `register_kwh`, `quality` |

\* `junk_lines` carries `0` truth records/cells, so `survived_pct` is vacuously `100.0%`, but it is marked `handled: false` due to `131` spurious rows (`-262` penalty points).

---

### What Went Wrong & Root Causes

#### A. The 3 Unhandled Hazards (`handled == false`)

##### 1. `local_time` — Local time, CDT or CST (`31.3%` survived, `69,871` records)
- **Hidden Pattern:** Meter clocks and head-ends emit wall-clock timestamps tagged with explicit zone abbreviations (`CDT` = UTC-5, `CST` = UTC-6) or numeric offsets (`-05:00`, `-06:00`) across multiple formats — including ctime strings (`"Wed Oct 28 00:30:00 CDT 2026"`), ISO-with-zone (`"2026-10-28T01:00:00 CDT"`), and space-separated strings (`"2026-10-28 09:00:00 CDT"`). On DST fall-back night, `01:30` occurs twice and only the `CDT` vs `CST` label distinguishes the two UTC intervals.
- **Concrete Failure:**
  - `raw`: `{"meter_id": "M-0159986", "interval_end": "Wed Oct 28 00:30:00 CDT 2026", "kwh": 0.159, "register": 32427.271, "quality": "A"}`
  - `field`: `meter_id` → **expected** `"M-0159986"` vs **got** `null` (entire row dropped).
- **Root Cause in `solution.py`:** `parse_datetime()` (`L285-L340`) only recognized numeric ISO offsets via `datetime.fromisoformat()` (which is why `"2026-10-28T01:30:00-05:00"` survived, yielding the `31.3%` survival rate). It had no mapping for `CDT`/`CST` abbreviations and no `strptime` format for `"%a %b %d %H:%M:%S %Y"`. Returning `None` caused `clean_record()` (`L667-L668`) to drop the entire record — directly explaining nearly all **47,666 missed keys** and dragging every orthogonal hazard down by ~6.6%.
- **Exact Fix:** Map timezone abbreviations (`CDT -> -05:00`, `CST -> -06:00`, `EDT -> -04:00`, `EST -> -05:00`, `UTC`/`GMT -> +00:00`, etc.) to explicit `timezone(timedelta(hours=...))` offsets before parsing, and add ctime (`"%a %b %d %H:%M:%S %Y"`) plus `YYYY-MM-DD[T ]HH:MM:SS <TZ>` patterns to `parse_datetime()`.

##### 2. `energy_units` — Wh in place of kWh (`82.8%` survived, `69,932` records)
- **Hidden Pattern:** Meters internally count watt-hours and head-ends express Wh in three ways: (1) a field named for the unit (`"wh": 489`), (2) a unit suffix inside the value (`"411 Wh"`), or (3) a sibling `"unit": "Wh"` field alongside `"kwh"` / `"register"`.
- **Concrete Failure:**
  - `raw`: `{"meter_id": "M-0136229", "interval_end": "2026-10-28T05:30:00Z", "kwh": "411", "register": "56293763.000", "quality": "A", "unit": "Wh"}`
  - `field`: `usage_kwh` → **expected** `"0.411"` vs **got** `"411.000"` (and `register_kwh` emitted `"56293763.000"` instead of `"56293.763"`).
- **Root Cause in `solution.py`:** `clean_record()` (`L670-L678`) handled Wh-named keys (`WH_USAGE_KEYS` / `WH_REGISTER_KEYS`) and `parse_number()` (`L187-L194`) handled inline unit suffixes, **but nothing inspected a sibling `"unit"` / `"uom"` / `"units"` field on the record**. Every sibling-`"unit": "Wh"` record was emitted 1,000× too large on both `usage_kwh` and `register_kwh`, accounting for the bulk of the `21,667` wrong `usage_kwh` and `18,897` wrong `register_kwh` cells.
- **Exact Fix:** Look up sibling unit keys (`unit`, `uom`, `units`, `energy_unit`) on the current record dict (excluding outer/before envelopes) and pass `as_wh=True` (or `as_mwh=True`) into `parse_number()` for both `usage` and `register` unless overridden by an inline value suffix.

##### 3. `junk_lines` — Lines that are not records (`handled: false`, `131` spurious rows, `-262` pts)
- **Hidden Pattern:** Collector heartbeats, poll summaries (valid JSON with no meter ID), raw log lines, and stray CSV headers share the feed topic.
- **Concrete Failure:** `my_status.json` records `rows_spurious = 131` (`penalty_points = 262`) and `junk_lines.handled = false`.
- **Root Cause in `solution.py`:** Three permissive fallbacks combined to fabricate rows out of non-meter traffic:
  1. `clean_record()` (`L641-L652`) scans **every** non-bookkeeping scalar field with `parse_meter_id()`, where `METER_DIGITS_RE` (`L116`) matches **any bare 5–7 digit integer** (`^\d{5,7}$`) — turning collector poll counts, PIDs, or batch IDs into synthetic `M-#######` IDs.
  2. `TIME_FALLBACK` (`L65-L68`, `L661-L665`) accepts generic `"timestamp"` / `"time"` / `"ts"` keys, and `align_end()` (`L343-L357`) rounds any timestamp up to the next `:00` / `:30` boundary.
  3. `kv_fallback()` (`L421-L441`) scrapes loose `key: value` pairs out of non-JSON log lines.
- **Exact Fix:** Restrict `parse_meter_id()` fallback scanning to explicit `M-?` prefixes (never promote arbitrary bare digits from unknown keys), require an explicit interval/reading key (or reject known collector/heartbeat `type` values) before falling back to generic `timestamp`, and disable `kv_fallback()` unless the line begins like a JSON object (`{`) containing a meter key.

---

#### B. Handled Hazards Below `95%` Survival (Secondary & Compounding Causes)

Because `local_time` dropped ~6.6% of all records independently of other mutations, **every orthogonal hazard inherits a ~93.3–93.4% survival ceiling**. Below is every `< 95%` hazard, separating genuine local bugs from cross-hazard collateral damage:

##### 4. `running_total` — Running totals, no usage (`91.3%` survived, `130,448` records)
- **Hidden Pattern:** Legacy meters emit only `register` (omitting `kwh`); `usage_kwh` must be derived from `register[t] - register[t - 30m]` in chronological interval order.
- **Concrete Failure:**
  - `raw`: `{"meter_id": "M-0136229", "register": 56293.974, "interval_end": "2026-10-28T06:00:00Z", "quality": "A"}`
  - `field`: `usage_kwh` → **expected** `"0.211"` vs **got** `null`.
- **Root Cause in `solution.py`:** Notice the exact same meter (`M-0136229`) from the `energy_units` failure 30 minutes earlier (`05:30:00Z`), where `"unit": "Wh"` left `prev_reg = 56293763.000` instead of `56293.763`. At `06:00:00Z`, `finalize()` (`L751-L755`) computed `delta = 56293.974 - 56293763.000 < 0` and suppressed it via `if delta >= 0:`. Similarly, whenever the preceding interval was dropped by `local_time`, `ts - prev_ts == 1800` (`L752`) failed and left `usage_kwh = None`. (This compounding explains why `running_total` sits at `91.3%`, ~2 points below the `93.3%` baseline, and why `usage_kwh` had `11,435` more missed cells than `meter_id`.)
- **Exact Fix:** Fixing `local_time` and `energy_units` eliminates both upstream breaks. Additionally, during `_merge()` (`L698-L703`), when a higher-rank record (e.g., actual or CDC correction) arrives with `usage=None` and a new `register`, **clear** any stale estimated `ou` to `None` so `finalize()` recomputes the true delta from registers instead of preserving the old estimate.

##### 5. `truncated` — Truncated lines (`92.3%` survived, `2,111` records)
- **Hidden Pattern:** Buffer-full collector writes cut lines mid-JSON; fields written before the cut remain valid while truncated trailing fields are lost (`null`).
- **Concrete Failure:** No single failure example emitted (`example: null`); wins on lines like `{"meter_id": "M-0136229", ..., "register": 56297.262, "q`.
- **Root Cause in `solution.py`:** Aside from ~6.6% `local_time` overlap, `close_truncated()` (`L385-L418`) appends a closing quote and `}` directly to a cut key or partial token (e.g., `,"q` becomes `,"q"}` — invalid JSON because there is no `: value`), forcing fallback to `kv_fallback()`. Worse, if a cut happened mid-number (e.g., `"kwh": 0.5` truncated from `0.523`) or mid-timestamp, `kv_fallback()` can still match the truncated scalar value as if it were complete.
- **Exact Fix:** Trim back to the last complete `key: value` pair before the final comma when closing truncated JSON, and discard the final dangling token (which may be a truncated number or timestamp) rather than parsing it.

##### 6. `quality_unknown` — Flag outside the contract (`92.5%` survived, `7,195` records)
- **Hidden Pattern:** Validation workflow states like `PENDING` or `HOLD` must map to `null` (not `"actual"` / `"estimated"`).
- **Concrete Failure:**
  - `raw`: `{"meter_id": "M-0231257", "interval_end": "2026-10-28 09:00:00 CDT", "kwh": 0.732, "register": 41254.325, "quality": "HOLD"}`
  - `field`: `meter_id` → **expected** `"M-0231257"` vs **got** `null` (dropped by `CDT` timestamp).
- **Root Cause in `solution.py`:** Primary loss is `local_time` overlap; additionally, `parse_quality()` (`L240-L245`) uses loose substring/prefix checks (`"actual" in s or s.startswith("act")`, `"estimat" in s`, `s in {"s"}`), which risks false-positively mapping non-contract workflow states (e.g., `"ACTIVE"` or `"SUSPENDED"`-like tokens) instead of returning `None` — contributing to the `433` wrong `quality` cells.
- **Exact Fix:** Replace substring/prefix heuristics in `parse_quality()` with exact allowlist membership on normalized tokens.

##### 7. `double_encoded` — JSON as a quoted string (`93.0%` survived, `17,509` records)
- **Hidden Pattern:** A producer double-serialized the JSON read as a string, either standalone (`"\"{...}\""`) or inside a queue envelope's `"value"` field (`{"topic": ..., "value": "{...}"}`).
- **Concrete Failure:**
  - `raw`: `"{\"meter_id\": \"M-0270852\", \"interval_end\": \"Wed Oct 28 01:00:00 CDT 2026\", \"kwh\": 0.359, ...}"`
  - `field`: `meter_id` → **expected** `"M-0270852"` vs **got** `null` (dropped by `CDT` timestamp).
- **Root Cause in `solution.py`:** Primary loss is `local_time`. Two subtle gaps in `solution.py` also explain the slight dip below `93.3%`: (1) `"value"` is missing from `WRAP_KEYS` (`L129-L132`), so Kafka-style envelopes relied on `expand_strings()` + `collect_dicts()` instead of true unwrapping, leaving the outer envelope's `"timestamp"` visible to `TIME_FALLBACK`; (2) `parse_raw()` (`L466-L471`) only called `try_json()` (not `repair_json_text()` / `close_truncated()`) on the inner string of a standalone double-encoded line, so double-encoded + broken/truncated JSON failed completely.
- **Exact Fix:** Add `"value"` to `WRAP_KEYS`, discard outer Kafka metadata once unwrapped, and recursively pass unwrapped string payloads back through full `parse_raw()`.

##### 8. `broken_json` — Broken JSON structure (`93.2%` survived, `17,465` records)
- **Hidden Pattern:** Collectors emit log prefixes, UTF-8 BOMs, stray trailing characters, inconsistent quoting, missing closing braces, or unescaped tabs inside JSON strings.
- **Concrete Failure:**
  - `raw`: `{"quality": "A", "interval_end": "2026-10-28 02:30:00 CDT", "meter_id": "M-0262933", "register": 51090.828, "kwh": 0.276`
  - `field`: `meter_id` → **expected** `"M-0262933"` vs **got** `null` (missing `}` was repaired, then dropped by `CDT`).
- **Root Cause in `solution.py`:** Beyond `local_time`, `try_json()` (`L378-L382`) calls `json.loads(s)` with default `strict=True`, rejecting unescaped tabs/control characters inside strings; and `repair_json_text()` (`L360-L375`) strips garbage *before* `{` but never trims stray trailing characters *after* the closing `}`.
- **Exact Fix:** Call `json.loads(s, strict=False)` in `try_json()` and trim trailing garbage after the matching final `}` in `repair_json_text()`.

##### 9. Cross-Hazard Collateral Group (`93.3%–93.4%` survived)
Six already-handled hazards sit right at the `~93.3%` baseline solely because ~6.6% of their records co-occurred with `local_time` or `energy_units`:
- **`numeric_strings` (`93.3%`, `36,013` records):** Failure example is the exact `"unit": "Wh"` record (`"kwh": "411"` → got `"411.000"`, expected `"0.411"`). String-to-Decimal parsing itself worked cleanly.
- **`whitespace_case` (`93.3%`, `44,147` records):** `example: null`; clean `M0167905` → `M-0167905` normalization, dragged down by co-occurring `local_time`/`energy_units`.
- **`extra_fields` (`93.3%`, `87,146` records):** Failure example is `"\"{\\\"meter_id\\\": \\\"M-0270852\\\", \\\"interval_end\\\": \\\"Wed Oct 28 01:00:00 CDT 2026\\\", ..., \\\"hes\\\": \\\"hes-a/4.2\\\"}\""` → dropped by `CDT`.
- **`interval_start` (`93.4%`, `43,695` records):** Failure example is `{"meter_id": "M-0128310", "interval_begin": "Wed Oct 28 01:00:00 CDT 2026", "register": 45269.188, "quality": "A"}` → `interval_begin` was in `START_KEYS`, but dropped by `CDT`.
- **`quality_codes` (`93.4%`, `51,858` records):** Failure example is Kafka-wrapped `{"interval_end": "Wed Oct 28 02:00:00 CDT 2026", ..., "quality": "Actual"}` → dropped by `CDT`.
- **`key_order` (`93.4%`, `262,752` records):** `example: null`; JSON parsing is inherently key-order invariant, so its `93.4%` survival is purely the dataset-wide baseline.

#### C. Bonus Subtle Bug: CDC `before`-Image & Merge Leakage (`cdc_envelope`, `96.5%` survived)
Even though `cdc_envelope` passed the `95%` threshold, its failure example exposes a real dual bug in `solution.py`:
- **Concrete Failure:**
  - `raw`: `{"before": {"meter_id": "M-0167905", "start_time": "2026-10-28T14:30:00Z", "kwh": 1.0, "register": null, "quality": "E"}, "op": "u", "after": {"quality": "A", "meter_id": "M-0167905", "register": 42949.426, "start_time": "2026-10-28T14:30:00Z"}, ...}`
  - `field`: `usage_kwh` → **expected** `"0.732"` vs **got** `"1.000"`.
- **Root Cause:** (1) `unwrap_record()` (`L575-L579`) merged `after` into `obj` **without deleting `"before"`**; when `after` omitted `"kwh"` (register-only actual), `collect_dicts()` still included `"before"`, so `lookup_norm()` pulled the stale estimate `kwh: 1.0` from `"before"`. (2) Even with `"before"` removed, `_merge()` (`L698-L703`) carried forward `ou` (`"1.000"`) when the higher-rank actual arrived with `usage=None`, blocking `finalize()` from computing `0.732` from the register delta.
- **Exact Fix:** For CDC envelopes, replace the record entirely with `obj["after"]` (discarding `"before"` and `"source"`), and in `_merge()` overwrite all value fields (`old[0], old[1], old[2] = usage, register, quality`) whenever `rank > ora` rather than coalescing stale lower-rank estimates.

---

### What Worked Well

- **Zero duplicate keys (`0` duplicates across `853,436` emitted rows):** Holding state in `self.held` and emitting exclusively from `finalize()` completely prevented duplicate-key penalties despite out-of-order late reads (`late_reads`: **98.2%**), batch replays (`duplicates`: **96.4%**), and out-of-order estimate/actual arrivals (`estimates`: **98.5%**).
- **Epoch timestamps (`epoch_ts`: `98.7%`, `40,377` records):** Auto-scaling seconds, milliseconds (`> 1e11`), and microseconds (`> 1e14`) with plausible year bounds handled numeric and string epochs cleanly.
- **Estimate-vs-Actual precedence (`estimates`: `98.5%`, `87,821` records):** Rank ordering (`correction=3 > actual=2 > estimated=1 > unknown=0`) ensured real reads always beat estimates even when an estimation replay arrived after the actual read.
- **Null spellings (`null_spellings`: `95.6%`, `23,712` records):** Normalizing `""`, `" "`, `"N/A"`, `"null"`, `"None"`, `"-"`, etc. to `None` prevented silent corruption penalties (`-1`) and earned `+1` on true nulls.
- **CDC & envelope recovery (`cdc_envelope`: `96.5%`, `50,891` records):** Promoting `after` and boosting CDC updates (`op: "u"`) to rank `3` correctly superseded earlier estimates across ~51K change events.
- **Interval-start shifting & register differencing:** Recognizing `START_KEYS` (`interval_start`, `interval_begin`, `start_time`) and deferring register deltas to sorted per-meter scans in `finalize()` allowed the solution to finish **Rank 1 / 14**.

---

## 5. Key Takeaways

1. **Always cover named timezone abbreviations and non-ISO wall-clock formats (`CDT`/`CST`, ctime).** In utility and telemetry domains, `datetime.fromisoformat()` is never enough — a single unsupported format (`"Wed Oct 28 00:30:00 CDT 2026"`) dropped `47,666` rows (`~5.3%` of the entire dataset) and cascaded into `running_total`.
2. **Check all three unit-encoding patterns — especially sibling `"unit"` / `"uom"` keys.** Handling Wh-named columns and inline `"Wh"` suffixes without checking sibling `"unit": "Wh"` cost `~40K` wrong numeric cells and broke downstream register differencing.
3. **Never coalesce stale lower-rank values onto higher-rank replacements, and always discard CDC `"before"` images.** When an actual read or CDC `after` image supersedes an estimate without `kwh`, retaining the old estimate (either via `"before"` leakage or `usage if usage is not None else ou`) silently corrupts the row and blocks register-delta derivation.
4. **Keep fallback heuristics tight to avoid spurious-row penalties (`-2` each).** Blindly scanning all fields for bare 5–7 digit integers (`METER_DIGITS_RE`) and falling back to generic `timestamp` keys turns collector heartbeats and log lines into fake meter rows.
5. **Build an O(1) canonical fast path and precompute all constants at module scope.** Rebuilding normalized key sets via regex on every record pushed runtime to `560.5s` (`37x median` work), dangerously close to the `600s` cliff. Checking exact canonical keys first (`rec.get("meter_id")`), precomputing lookup sets once, and storing integer epoch timestamps instead of re-parsing ISO strings in `finalize()` will cut runtime by an order of magnitude.

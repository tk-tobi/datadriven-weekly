# Week 14 — The Tap

> Turning 1,000,000 multi-SDK mobile (iOS, Android) and web collector events—including 1-pixel fallbacks, skewed phone clocks/calendars, non-unique ad IDs, retries, and shared family tablets—into 1 clean analytics row per event under strict 512 MB RAM and 600 s runtime caps.

> **Platform Status:** 🟡 **Submitted (Awaiting Freeze & Reveal)** — Submission `#349` accepted with `sanity_status: ok` (`2026-12-19 15:43 UTC`). Freezes & reveals `2026-12-20 16:00 UTC`.

## Scorecard (Pre-Reveal)

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-14` |
| **Shape** | `stream` (Python 3.12, stdlib allowlist only) |
| **Submission ID** | `#349` (`counts_for_run: true`) |
| **Static Check & Resilience** | `accepted: true` · `verdict: looks_resilient` (`0` findings) |
| **Sample Accuracy** | **100.00%** (`70 / 70` cells right, `0` wrong, `0` silent, `0` spurious) |
| **Sanity Run (`300` records)** | `ok` (`300 / 300` schema, `300 / 300` rows, `300 / 300` unique keys, `0` crashes) |
| **Sanity Pace Projection** | `58.8 s` / `600.0 s` cap (local 100k benchmark: `1.47 s` → `14.7 s` projected) |
| **Sanity Memory Projection** | `285.4 MB` / `512.0 MB` cap (local 100k `tracemalloc`: `11.8 MB` → `~118.5 MB` projected) |
| **Hazard Classes** | `38` |

---

## 1. Problem Overview

### Domain Story
A company runs an app on **iOS**, **Android**, and **Web**. Each app has shipped multiple SDK releases over the years, and old SDKs remain in the wild. Events flow to a collector (1 line per event, `1,000,000` lines total). Analytics needs **one deduplicated row per `event_id`** to measure users, sign-ups, and purchases.

### Output Schema Contract

| Column | Type | Nullability | Contract Rules |
| :--- | :--- | :--- | :--- |
| `event_id` | `text` | **KEY, not null** | Lowercase hyphenated UUID (`8-4-4-4-12`). Duplicate key costs `-2`. |
| `event_name` | `enum` | nullable | Snake-case in `{app_open, screen_view, search, sign_up, sign_in, sign_out, add_to_cart, purchase}`; anything else is `null`. |
| `event_time` | `timestamp` | **not null** | `received_at - (sent_at - client_ts)` in ISO 8601 UTC seconds precision (`YYYY-MM-DDTHH:MM:SSZ`); fallback to `received_at` when wait is unusable. |
| `user_id` | `text` | nullable | Signed-in user ID as string; anonymous events inherit whoever signs in next on the same valid `device_id`. |
| `device_id` | `text` | nullable | Lowercase install ID; non-unique / placeholder IDs (e.g. zeroed IDFA, emulator constant) must be `null`. |
| `platform` | `enum` | **not null** | One of `{ios, android, web}` representing which of the 3 apps sent the event. |
| `app_version` | `text` | nullable | `major.minor.patch` string; build numbers alone must be `null`. |

### Constraints
- `1,000,000` ordered lines, `512 MB` memory cap, `600 s` runtime cap.
- Strict stdlib allowlist (`collections`, `csv`, `dataclasses`, `datetime`, `decimal`, `enum`, `functools`, `hashlib`, `html`, `itertools`, `json`, `math`, `re`, `string`, `time`, `typing`, `unicodedata`, `zoneinfo` — notably **no** `bisect`, `urllib`, `uuid`, `base64`, or `sys`).
- Scoring: `+1` right value (including right `null`), `0` silent `null`, `-1` wrong value, `-2` spurious or duplicate row.

---

## 2. Solution Architecture & Design Rationale

```mermaid
flowchart LR
    A["Raw Line"] --> B["Parser<br/>(JSON / Dirty JSON / Array / 1px HTTP & Query)"]
    B --> C["Field Extractor<br/>(Fast Path + Multi-SDK Aliases & Context)"]
    C --> D{"Debug / Dev Build?"}
    D -- Yes --> X1["Drop (no row, no state)"]
    D -- No --> E["Clean event_id & Dedup Check"]
    E -- Invalid / Already Emitted --> X2["Skip"]
    E -- New --> F["Compute event_time<br/>(Calendars, Units, 0..7d Wait)"]
    F --> G["Clean event_name, user_id,<br/>device_id, platform, app_version"]
    G --> H{"sign_in / sign_up<br/>with user_id & device_id?"}
    H -- Yes --> I["Record (event_time, user_id)<br/>in _signins[dev]"]
    G --> J{"Settled?<br/>(has user_id OR device_id is None)"}
    J -- Yes --> K["Emit immediately &<br/>add 128-bit int to _emitted"]
    J -- No --> L["Hold compactly in _held_by_dev[dev]"]
    L --> M["Watermark Flush (>7d+1h past sign-in)<br/>& finalize() bisect_left lookup"]
    M --> K
```

### Key Design Decisions
1. **Event-Time User Stitching for Shared Tablets & 7-Day Offline Queues**:
   - Anonymous events (`user_id is None` and valid `device_id`) cannot be forward-filled (breaks shared tablets after `sign_out`) and cannot use a single `device -> user` map (overwrites Dad's events with Mom's).
   - Instead, `_signins[device_id]` stores a sorted timeline of `(event_time, user_id)` for all `sign_in` and `sign_up` events. Each anonymous event resolves via pure-Python binary search (`_bisect_left_ts`) to the earliest sign-in with `sign_in_ts >= event_time`.
   - Non-unique `device_id`s (such as iOS ATT-denied `00000000-0000-0000-0000-000000000000`, Android `9774d56d682e549c`, dummy MAC `02:00:00:00:00:00`, all-same-char IDs) are nullified **before** stitching, so anonymous rows without a valid `device_id` emit immediately with `user_id = None` and never cross-contaminate users.
2. **Memory-Bounded Streaming & Watermark Flushing**:
   - Settled rows (already have `user_id` or have `device_id is None`) emit immediately in `process()`.
   - Deduplication stores 128-bit `int` keys in `_emitted` (~78 MB for 1M unique UUIDs) rather than 36-char strings.
   - Every `25,000` records, `_flush_settled()` drains held anonymous events whose matched sign-in is older than `watermark - (7d + 1h)` (guaranteed safe against 7-day offline queues), using a poison-resistant watermark (`_advance_wm`) that requires 10 corroborating records before accepting >2-day jumps.
3. **Authoritative `platform` Resolution**:
   - Older web SDKs report browser OS (`ios`, `android`, `MacIntel`, `Win32`, `Linux armv8l`, User-Agent strings) in `platform`. Checking `sdk` first (`web/...` → `web`) and 1-pixel beacon detection (`is_pixel` → `web`) overrides misleading browser OS values while preserving true native `ios` / `android` apps.
4. **Locale, Calendar & Clock Normalization**:
   - `_ascii_digits()` and `_fold_lower()` handle Arabic-Indic/Persian/Thai/Devanagari numerals, Arabic decimal/thousands separators, and Turkish `İ`/`ı`.
   - `_parse_ts()` handles Unix `s`/`ms`/`us`/`ns` (using `>= 1e11` for ms so 11-digit Buddhist Era seconds `~1.89e10` are never misdivided), mixed units, Apple Cocoa 2001 epoch, Thai Buddhist Era (`+543`), Japanese Reiwa (`+2018`), ROC (`+1911`), Persian Solar Hijri (Jalali), Islamic Hijri, 12-hour/CJK AM/PM, timezone offsets/abbreviations, and ambiguous `DD/MM/YYYY` rollovers.
   - Device wait `sent_at - client_ts` is accepted iff `0 <= wait <= 604800` (7 days) and not `(0, 0)`; otherwise `event_time` falls back cleanly to `received_at`.
5. **1-Pixel Image Beacons & Multi-SDK Envelopes**:
   - Parses raw Apache/Nginx CLF access logs, ISO-prefixed `GET /p.gif?...`, bare query strings, JSON-wrapped pixel URLs/params, URL-encoded JSON `?payload=%7B...%7D`, HTML `&amp;`, JSON array batches, and nested Segment-style `context`/`app`/`device`/`timing`/`meta` payloads—while short-circuiting when top-level `event_id` is already present so normal events carrying `items`/`url`/`params` are never mutated or dropped.

---

## 3. Verification Gate Summary

Ran our 5-stage verification gate prior to submission:
1. **Contract & Sample**: `weekly_check` (`accepted: true`, `looks_resilient`, `0` findings) + `weekly_run_sample` (`70/70`, `1.0` score).
2. **Adversarial Suite** ([test_solution.py](test_solution.py)): 12 test suites covering 40+ hazard classes (UUIDs, event aliases/negations, calendars/clocks/units, web browser platform override, zeroed IDFA/emulator MAC, build numbers, debug builds, all pixel formats, shared-tablet & 7-day out-of-order stitching, malformed JSON/batches).
3. **Independent Blind Audit**: Caught and fixed P0/P1/P2 defects before first submission (extreme numeric `received_at` `fromtimestamp` overflow, `_expand_dict` collision on `items`/`url`/`params`, watermark poisoning, lowercase Buddhist `t`/`z`, `3.5.0-development`/`-dbg`, localized truthy debug flags, `Linux armv8l`, Android dummy MAC, non-ASCII zero `user_id`, `+` hex UUID bypass, negation prefix on dotted events).
4. **Regression Lock**: Re-ran full suite after compaction and exception-guard edits (`13 / 13` passing).
5. **Scale & Memory Benchmark**: 100k mixed realistic records ran in `1.47 s` (`14.7 s` projected 1M) at `11.8 MB` peak `tracemalloc` (`~118.5 MB` projected 1M); MCP sanity run passed `300/300` at `58.8 s` / `285.4 MB` projected.

---

## 4. Post-Reveal Retrospective

*Pending reveal on `2026-12-20 16:00 UTC`. After reveal, run `weekly_my_status(week_id="week-14")`, save to `artifacts/my_status.json`, and fill in final rank, score, per-field breakdown, and missed hazards.*

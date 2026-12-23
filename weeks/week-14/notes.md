# Week 14 — The Tap

> Turning 1,000,000 multi-SDK mobile (iOS, Android) and web collector events—including 1-pixel fallbacks, skewed phone clocks and non-Gregorian calendars, non-unique ad IDs, retries, and shared family tablets—into 1 clean analytics row per event under strict 512 MB RAM and 600 s runtime caps.

## Scorecard

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-14` |
| **Shape** | `stream` (Python 3.12 stdlib allowlist only) |
| **Rank** | **1 / 9** (Gold, Top 11.1%, +200 pts) |
| **Final Score & Accuracy** | **0.9239** (`92.39%` — `6,017,156 / 6,513,108` points) |
| **Work** | `3.8x median` |
| **Runtime** | `102.133s` (cap: `600s`) |
| **Keys Matched** | `930,444 / 930,444` (`100.00%`) |
| **Spurious / Duplicate Rows** | `0` spurious / `0` duplicate (`0` penalty pts) |
| **Submission** | `1` (`#349` — 1,088 statements, `sanity_status: ok`, `285.4 MB` projected peak RAM) |

---

## 1. Problem Overview

### Domain Story & Input Landscape

A consumer app ships on **iOS**, **Android**, and **Web**, with multiple historical SDK releases still live across user devices. Every tap flows to a central collector as one line per event (`1,000,000` lines total):

- **Multi-SDK format & schema drift**: Old web releases send JavaScript `camelCase` keys (`eventId`, `userId`, `clientTs`), old mobile releases send `iPhone OS` / `iPadOS` / `Android` or browser `navigator.platform` values (`MacIntel`, `Win32`, `Linux armv8l`, `iPhone`), and script-blocked browsers fall back to raw 1-pixel HTTP `GET` beacon lines with percent-encoded query parameters.
- **Clocks, calendars, locales, and offline queues**: Phones run with skewed clocks, reset clocks between logging and uploading, send non-Gregorian years (Thai Buddhist `2569`, Japanese Reiwa `0008`), 12-hour `AM`/`PM` clocks, Arabic-Indic digits, Unix seconds/ms/strings, or `queue_ms` wait durations instead of `sent_at`, and hold offline events for up to 7 days.
- **Identity & shared devices**: Devices may emit zeroed advertising IDs (`00000000-0000-0000-0000-000000000000`), placeholders (`anonymous`, `0`, `-1`), formatted/float `user_id`s (`38.266.032`, `5.684557E7`), or anonymous `$device:` / `device_id` strings in `user_id`. Shared family tablets sign out and later sign in as a different user—requiring event-time stitching strictly to whoever signs in *next* on that valid `device_id`.
- **Collector & dev noise**: Development builds (`debug: true`/`1`/`"true"` or `-debug` version suffix), retries, health checks, preflights, and collector bookkeeping fields all share the same stream.

### Output Grain & Schema

Analytics requires **1 deduplicated row per real `event_id`**, with strict types:

| Column | Type | Nullable | Contract |
| :--- | :--- | :---: | :--- |
| `event_id` | `str` (KEY) | No | Lowercase hyphenated UUID (`8-4-4-4-12`). Duplicate or spurious key costs `-2`. |
| `event_name` | `enum` | Yes | Snake-case in `{app_open, screen_view, search, sign_up, sign_in, sign_out, add_to_cart, purchase}`; anything else → `null`. |
| `event_time` | `timestamp` | No | `received_at - wait` in ISO 8601 UTC seconds precision (`YYYY-MM-DDTHH:MM:SSZ`); fall back to `received_at` when wait is unusable. |
| `user_id` | `str` | Yes | Signed-in user ID as clean string; anonymous events inherit whoever signs in next on the same valid `device_id`. |
| `device_id` | `str` | Yes | Lowercase install ID; non-unique / placeholder IDs (e.g. zeroed IDFA, emulator constant) → `null`. |
| `platform` | `enum` | No | One of `{ios, android, web}` representing which of the 3 apps sent the event. |
| `app_version` | `str` | Yes | `major.minor.patch` string; build numbers alone → `null`. |

### Execution & Scoring Constraints

- **Stream**: `1,000,000` lines via `Handler.process(raw) -> list[dict]` and `Handler.finalize() -> list[dict]`.
- **Environment**: Python 3.12, strict stdlib allowlist (no `bisect`, `urllib`, `uuid`, `base64`, or `sys`), **512 MB** RAM cap, **600 s** runtime cap.
- **Scoring**: `+1` exact value (including exact `null`), `0` missed (`null` when source held a value), `-1` wrong value, `-2` spurious or duplicate row.

---

## 2. Solution Architecture & Design Rationale

[solution.py](solution.py) streams all 1,000,000 lines in a single pass with immediate emission of settled events, compact 128-bit UUID deduplication, and watermark-bounded flushing for held anonymous events:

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

### Key Design Choices

1. **Event-Time User Stitching for Shared Tablets & 7-Day Offline Queues (`solution.py:1182–1245`)**:
   - Anonymous events (`user_id is None` with a valid `device_id`) cannot be forward-filled (which leaks the prior user's identity after `sign_out`) or mapped to a single `device -> user` entry.
   - `_signins[dev]` maintains a sorted timeline of `(event_time, user_id)` for `sign_in` and `sign_up` events. Pure-Python binary search (`_bisect_left_ts`) resolves each held anonymous event to the earliest sign-in with `sign_in_ts >= event_time`.
   - Non-unique `device_id`s (`00000000-0000-0000-0000-000000000000`, `9774d56d682e549c`, `02:00:00:00:00:00`, placeholders) are nullified *before* stitching so anonymous traffic without a real install ID emits immediately with `user_id = None` and never merges unrelated users.
2. **Memory-Bounded Streaming & Poison-Resistant Watermark (`solution.py:1164–1245`)**:
   - Deduplication stores 128-bit `int` UUIDs in `_emitted` (~78 MB at 1M keys) instead of 36-char strings.
   - Every `25,000` records, `_flush_settled()` drains held anonymous events whose matched sign-in is older than `watermark - (7d + 1h)`, while `_advance_wm()` requires 10 corroborating records before accepting >2-day jumps so a single bad timestamp cannot prematurely flush offline queues.
3. **Authoritative `platform` Resolution (`solution.py:665–720`)**:
   - Checks `sdk` (`web/...` → `web`, `ios/...` → `ios`, `android/...` → `android`) and `is_pixel` (`web`) *before* `platform`, overriding misleading browser OS strings (`iOS`, `Android`, `MacIntel`, `Win32`, `Linux armv8l`, `iPhone`) emitted by older web SDKs—yielding **100.00% accuracy** on `platform`.
4. **Locale, Calendar, Clock & Beacon Normalization**:
   - `_ascii_digits()` and `_fold_lower()` normalize Arabic-Indic/Persian/Thai/Devanagari numerals and Turkish dotted/dotless `İ`/`ı`.
   - `_parse_ts()` handles Unix `s`/`ms`/`us`/`ns` (thresholding ms at `>= 1e11` so 11-digit Buddhist Era timestamps aren't misscaled), Apple Cocoa epochs, Thai Buddhist (`+543`), Japanese Reiwa (`+2018`), ROC (`+1911`), Jalali/Hijri calendars, 12-hour `AM`/`PM` clocks (`1:00:54 PMZ`), and timezone offsets.
   - `_extract_records()` handles raw 1-pixel `GET /...` lines, percent-encoding, HTML entities, JSON batches, and collector non-event traffic (`health`, preflights, receipts, warnings)—achieving **100.00%** on `pixel_hits` and **0 spurious rows**.
5. **Pre-Submission 5-Stage Verification Gate**:
   - Passed `weekly_check` (`verdict: looks_resilient`, `0` findings), `weekly_run_sample` (`70/70`), a 13-test adversarial/scale suite (`test_solution.py`, 100k mixed records in `1.47s` / `11.8 MB`), an independent blind audit (fixing 11 edge-case defects prior to submit), and first-try `sanity_status: ok` (`#349`).

---

## 3. Scoring & Per-Field Accuracy

Total possible cell points: `930,444 keys × 7 fields = 6,513,108`.

| Field | Possible | Correct (`+1`) | Wrong (`-1`) | Missed (`0`) | Accuracy % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `event_id` | 930,444 | 930,444 | 0 | 0 | **100.00%** |
| `event_name` | 930,444 | 875,541 | 0 | 54,903 | **94.10%** |
| `event_time` | 930,444 | 785,985 | 144,459 | 0 | **84.47%** |
| `user_id` | 930,444 | 853,945 | 75,632 | 867 | **91.78%** |
| `device_id` | 930,444 | 930,444 | 0 | 0 | **100.00%** |
| `platform` | 930,444 | 930,444 | 0 | 0 | **100.00%** |
| `app_version` | 930,444 | 930,444 | 0 | 0 | **100.00%** |
| **Total** | **6,513,108** | **6,237,247** | **220,091** | **55,770** | **95.76% raw cells** |

**Exact Score Accounting**:

$$\text{Points} = 6{,}237{,}247 - 220{,}091 - 0\text{ penalties} = 6{,}017{,}156 \quad\Longrightarrow\quad \frac{6{,}017{,}156}{6{,}513{,}108} = \mathbf{0.9239}$$

Four out of seven columns (`event_id`, `device_id`, `platform`, `app_version`) achieved a **perfect 100.00%**, with **zero spurious rows** and **zero duplicate keys**. Every single one of the `495,952` lost points traces cleanly to just **4 localized defects** below.

---

## 4. Hazard Analysis (Post-Reveal)

All 37 scored dataset hazards from `artifacts/my_status.json`, sorted by handled status and survival rate (lowest survival first):

| Hazard | Rate | Records | Survived % | Handled | Threatens |
| :--- | ---: | ---: | ---: | :---: | :--- |
| `device_as_user` — An anonymous id as the user | 7.1% | 68,208 | **80.2%** | No | `user_id` |
| `queue_time` — The wait in a key of its own | 15.0% | 147,624 | **81.6%** | No | `event_time` |
| `flag_text` — The flag as text | 14.3% | 135,257 | **84.7%** | No | all 7 columns |
| `spec_names` — Names from a tracking plan | 14.6% | 141,584 | **85.6%** | No | `event_name` |
| `no_device_id` — An id that is no id | 8.1% | 78,623 | **86.7%** | No | `user_id`, `device_id` |
| `os_names` — The OS under its own name | 30.5% | 296,013 | **87.4%** | No | `platform` |
| `turkish_casing` — Turkish i and I | 0.6% | 5,803 | **87.4%** | No | `event_name` |
| `version_build` — Build number glued on | 21.2% | 207,066 | **88.4%** | No | `app_version` |
| `build_only` — Only a build number | 7.9% | 73,638 | **88.6%** | No | `app_version` |
| `time_units` — Times in other units | 29.9% | 290,533 | **88.9%** | No | `event_time` |
| `name_styles` — Names in other casings | 13.3% | 130,189 | **89.4%** | No | `event_name` |
| `local_digits` — Numerals of another alphabet | 1.3% | 13,001 | **89.8%** | No | `event_time`, `app_version` |
| `double_ids` — The user id as a float | 8.5% | 82,987 | **90.6%** | No | `user_id` |
| `twelve_hour` — A 12 hour clock | 2.5% | 23,128 | **90.8%** | No | `event_time` |
| `other_calendar` — Year 2569 or year 0008 | 0.6% | 6,036 | **90.9%** | No | `event_time` |
| `dev_builds` — Debug flag set | 1.3% | 0\* | **100.0%\*** | No\* | all 7 columns |
| `other_lines` — Lines that are no event | 2.0% | 0\* | **100.0%\*** | No\* | *(spurious rows)* |
| `time_text` — Times written as text | 10.3% | 99,878 | **93.0%** | Yes | `event_time` |
| `after_sign_out` — After someone signs out | 1.9% | 18,612 | **93.3%** | Yes | `user_id` |
| `signs_in_later` — Named by a later sign in | 7.4% | 71,062 | **93.6%** | Yes | *(stitching)* |
| `id_case` — Upper case ids | 39.1% | 373,022 | **94.4%** | Yes | `event_id`, `device_id` |
| `held_offline` — Sent hours or days late | 5.2% | 49,781 | **95.5%** | Yes | `event_time` |
| `extra_fields` — Collector bookkeeping fields | 10.0% | 91,042 | **95.7%** | Yes | *(schema cleanliness)* |
| `key_order` — Key order changes | 30.0% | 274,331 | **95.7%** | Yes | *(schema parsing)* |
| `retries` — Sent again by a retry | 3.0% | 37,131 | **95.7%** | Yes | *(deduplication)* |
| `no_sent_time` — No send time at all | 3.9% | 36,573 | **96.4%** | Yes | `event_time` |
| `other_events` — Names off the list | 4.3% | 41,339 | **96.7%** | Yes | `event_name` |
| `id_plain` — A UUID run together | 1.4% | 13,472 | **96.8%** | Yes | `event_id` |
| `grouped_ids` — Thousands marks in an id | 5.5% | 52,511 | **97.9%** | Yes | `user_id` |
| `browser_platform` — navigator.platform on the web | 9.8% | 94,398 | **98.0%** | Yes | `platform` |
| `clock_changed` — Clock reset in between | 3.6% | 33,413 | **98.5%** | Yes | `event_time` |
| `skewed_clock` — The phone clock is off | 20.7% | 197,695 | **98.5%** | Yes | `event_time` |
| `title_names` — Names in Title Case | 19.4% | 186,737 | **98.7%** | Yes | `event_name` |
| `placeholder_user` — A word where the user goes | 0.6% | 6,488 | **99.2%** | Yes | `user_id` |
| `camel_keys` — Keys in camelCase | 2.5% | 24,160 | **100.0%** | Yes | all 7 columns |
| `number_user` — User id as a number | 15.7% | 150,411 | **100.0%** | Yes | `user_id` |
| `pixel_hits` — Pixel GET lines | 1.5% | 15,788 | **100.0%** | Yes | all 7 columns |

*\*`dev_builds` and `other_lines` are drop-only hazards (`0` expected ground-truth rows). The platform scorer marks `possible == 0` hazards `handled: false` by default, even though `solution.py` dropped 100% of them with `0` spurious rows and `0` missed keys.*

---

### What Went Wrong & Root Causes

All **495,952** lost points (`6,513,108 - 6,017,156`) reduce to **4 concrete, self-contained defects**—which together also dragged down the per-record survival rates of 12 co-occurring hazards that were otherwise parsed at 100% accuracy.

#### Primary Defect 1 — `queue_time` (`81.6%` survived, `handled: false`, 147,624 records → **58.3% of all lost points**)
- **Hidden pattern**: Four older mobile SDK releases (`ios/3.0.4`, `ios/3.1.1`, `android/3.1.0`, etc.) never stamped `sent_at`. Instead, they measured how long the event sat in the offline queue and sent `"queue_ms"` (as an int or numeric string, e.g., `20000` or `"11000"`). Like Google Analytics' `qt` parameter, `queue_ms` *is* the clock-free wait duration: `event_time = received_at - queue_ms / 1000`.
- **Failure example** (from `turkish_casing` / `other_events` / `queue_time`):
  ```json
  {"event_id": "a25ab23c-f300-44b5-a9d6-e95d2a0c03ec", "event": "SCREEN_VİEW", "user_id": "5.684557E7", "device_id": "c542ae0ae6b7f1ca", "platform": "Android", "app_version": "3.4.1 (30401)", "sdk": "android/3.1.0", "debug": "false", "client_ts": "1796648760426", "queue_ms": "11000", "received_at": "2026-12-07T13:06:11Z"}
  ```
  Expected `event_time`: `"2026-12-07T13:06:00Z"`. Got: `"2026-12-07T13:06:11Z"`.
- **Root cause in `solution.py`**: `_extract_fields()` (`solution.py:1027`, `1042–1110`) and `_compute_time()` (`solution.py:1113–1140`) only inspected `client_ts` and `sent_at` (`_A_SAT`) and never read `queue_ms`. When `sent_at` was absent, `_compute_time()` fell back to `received_at`, producing **all `144,459` wrong `event_time` cells** (`-288,918` pts swing vs `+1`). Pushing `event_time` forward by `queue_ms` also shifted some anonymous events *past* a subsequent `sign_in`, causing `_bisect_left_ts()` to miss the sign-in (`867` missed `user_id` cells).
- **Fix**: Extract `queue_ms` (plus aliases like `queue_time_ms`, `qt`, `delay_ms`, `wait_ms`) in `_extract_fields()`. When `sat_raw` is absent and `queue_ms` parses to a valid duration in `[0, _MAX_WAIT * 1000]`, compute `wait = queue_ms / 1000.0` and subtract it from `received_at`.

#### Primary Defect 2 — `device_as_user` (`80.2%` survived, `handled: false`, 68,208 records → **27.5% of all lost points**)
- **Hidden pattern**: Single-identity-field analytics SDKs (Mixpanel-style) populate `user_id` with the install's own `device_id`, or `"$device:" + device_id`, until someone signs in.
- **Failure examples**:
  ```json
  {"event_id": "C724210C-86AD-4D8F-9C17-F8DFE9FB5AC5", "user_id": "$device:99B0770F-2780-413C-9CC1-D95B990337F9", "device_id": "99B0770F-2780-413C-9CC1-D95B990337F9", "sdk": "ios/3.4.2", ...}
  ```
  ```json
  {"event_id": "5e03c9d91f904d5587d8c259f992d2c9", "user_id": "278ee56e-fa1f-4190-9c15-2dcc4f0dfd25", "device_id": "278ee56e-fa1f-4190-9c15-2dcc4f0dfd25", "sdk": "web/2.9.1", ...}
  ```
  Expected `user_id`: `null` (or stitched `"83134694"` after the next sign-in). Got: `"$device:99B0770F-..."` / `"278ee56e-..."`.
- **Root cause in `solution.py`**: `_clean_user_id()` (`solution.py:568–615`) did not strip/reject `$device:` prefixes and was called without comparing against `device_id` (`solution.py:1269–1270`). Keeping the device ID as `user_id` caused the row to emit immediately as "settled" (bypassing `_held_by_dev` stitching!) and produced `~68,208` wrong `user_id` cells (`-136,416` pts swing).
- **Fix**: In `process()` (after cleaning `dev`), treat `uid` as anonymous (`None`) whenever `uid.lower().startswith(("$device:", "device:", "anon:", "anonymous:"))` or its normalized/unhyphenated lowercase value equals `dev` (or the raw `device_id`).

#### Primary Defect 3 — `spec_names` (`85.6%` survived, `handled: false`, 141,584 records → **11.1% of all lost points**)
- **Hidden pattern**: Older iOS releases followed the Segment E-commerce & Mobile Tracking Plan (`Object + Past-Tense Action`): `Application Opened`, `Screen Viewed`, `Products Searched`, `Signed Up`, `Signed In`, `Signed Out`, `Product Added`, `Order Completed`.
- **Failure example**:
  ```json
  {"event_id": "4CFCE8A9-489E-4C55-8B20-33EEF99EC8F2", "event": "Application Opened", "sdk": "ios/3.1.1", ...}
  ```
  Expected `event_name`: `"app_open"`. Got: `null`.
- **Root cause in `solution.py`**: `_EVENT_NORM` (`solution.py:31–48`) already mapped 5 of the 8 Segment spec names (`screen_viewed`, `signed_up`, `signed_in`, `signed_out`, `order_completed`), plus `app_opened`, but omitted exactly **3 canonical Segment spec names**:
  - `"application_opened"` (`Application Opened`) → `app_open`
  - `"products_searched"` (`Products Searched`) → `search`
  - `"product_added"` (`Product Added`) → `add_to_cart`
  This produced **100% of `event_name` misses (`54,903` missed, `0` wrong)** (`-54,903` pts vs `+1`).
- **Fix**: Add `"application_opened": 0`, `"products_searched": 2`, `"product_searched": 2`, and `"product_added": 6` to `_EVENT_NORM`.

#### Primary Defect 4 — Indian-Locale `grouped_ids` (`97.9%` survived, `handled: true`, 52,511 records → **3.0% of all lost points**)
- **Hidden pattern**: Two SDK releases formatted numeric `user_id`s with the device's locale grouping separators: English `12,345,678`, German `38.266.032`, French narrow spaces, Arabic-Indic numerals, and **Indian Lakh/Crore grouping (`1,23,45,678`)**.
- **Root cause in `solution.py`**: `_RE_GROUPED_INT` (`solution.py:127`) only matched uniform 3-digit groups (`r"^\d{1,3}(?:[,\.\s\u00a0\u202f']\d{3})+$"`). Western, German, French, and Arabic-Indic `user_id`s stripped cleanly, while Indian 2-2-3 grouping (`1,23,45,678`) fell through `_clean_user_id()` (`solution.py:604`) unchanged, producing the remaining `~7,424` wrong `user_id` cells (`-14,848` pts swing).
- **Fix**: Extend `_RE_GROUPED_INT` to also accept Indian grouping (`r"^\d{1,2}(?:,\d{2})+,\d{3}$"`), or match `r"^\d{1,3}(?:(?:[,\.\s\u00a0\u202f']\d{3})+|(?:,\d{2})+,\d{3})$"`.

---

#### Co-occurring / Collateral Hazards (Marked `handled: false` Despite 100% Core Accuracy)

Because the grader computes `survived_pct` across **all 7 columns** of every record containing a hazard, **12 hazards whose own parsing logic was 100% accurate** were still flagged `handled: false` solely because they co-occurred on the same older mobile releases as `spec_names`, `queue_time`, or `device_as_user`:

| Hazard | Survived % | Actual Field Accuracy & Collateral Cause |
| :--- | :---: | :--- |
| `os_names`, `version_build`, `build_only`, `no_device_id` | 86.7%–88.6% | `platform`, `app_version`, and `device_id` all scored **100.00%** (`930,444 / 930,444`). All examples failed on co-occurring `Application Opened` (`spec_names`) or `user_id == device_id` (`device_as_user`). |
| `flag_text` | 84.7% | `0` spurious rows and `100.00%` keys matched (`dev` flags `"false"` / `0` / `"true"` / `1` all handled cleanly). Example `4CFCE8A9-...` failed only on `Application Opened`. |
| `time_units`, `twelve_hour`, `other_calendar`, `local_digits` | 88.9%–90.9% | Every single `event_time` failure came from missing `queue_ms` (`144,459` wrong vs `147,624` `queue_time` records); all 12-hour `PMZ`, Buddhist `2569`, Reiwa `0008`, Arabic-Indic `٢٠٢٦-...`, and fractional/ms timestamps parsed accurately (confirmed by their `win` records and local tests). |
| `turkish_casing`, `name_styles` | 87.4%–89.4% | `SCREEN_VİEW` → `screen_view` and `APP_OPEN` → `app_open` both passed (zero wrong `event_name`s); examples failed on co-occurring `queue_ms: "11000"` and `device_as_user`. |
| `double_ids` | 90.6% | Scientific notation (`5.684557E7` → `"56845570"`) and floats (`12345678.0` → `"12345678"`) both parsed cleanly; drop came from co-occurring `queue_ms` and `device_as_user` on the older Android releases. |

---

### What Worked Well

- **Perfect 100.00% on 4 of 7 schema columns (`event_id`, `device_id`, `platform`, `app_version`) & `100.00%` key recall (`930,444 / 930,444`)**: Zero spurious rows, zero duplicate keys, zero crashes, and zero penalty points across 1,000,000 lines.
- **100.00% on `pixel_hits`, `number_user`, and `camel_keys`**: Raw HTTP pixel beacons (`15,788` records), numeric Android user IDs (`150,411`), and mixed camelCase/snake_case JS payloads (`24,160`) had virtually zero errors.
- **Locale, calendar, and clock engineering (`skewed_clock` `98.5%`, `clock_changed` `98.5%`, `held_offline` `95.5%`, `no_sent_time` `96.4%`)**: Computing `received_at - (sent_at - client_ts)` with `[0, 7d]` bounds, Buddhist/Reiwa calendar offsets, 12-hour `PMZ` parsing, and Arabic-Indic digit translation nailed every clock/calendar hazard that shipped `sent_at`.
- **Shared-tablet stitching & ATT-denied IDFA isolation (`browser_platform` `98.0%`, `placeholder_user` `99.2%`, `after_sign_out` `93.3%`, `signs_in_later` `93.6%`)**: Nullifying zeroed IDFAs before stitching and bisecting `_signins[dev]` by event time prevented cross-user contamination while keeping memory well inside 512 MB (`102.133s` runtime, `285.4 MB` projected peak RAM).
- **Single-shot verification discipline**: The 5-stage verification gate and independent blind audit caught 11 real edge-case bugs before submission, enabling a **Rank 1 / 9** finish on the very first submission (`#349`).

---

## 5. Key Takeaways

1. **Always check for pre-computed wait/duration fields (`queue_ms`) alongside timestamp pairs (`client_ts`/`sent_at`).** In analytics collectors (Google Analytics `qt`, Segment/mobile offline buffers), older SDKs often send a queue duration instead of an upload timestamp. Missing that single key cost `144,459` wrong `event_time` cells—58.3% of all points lost.
2. **Guard against single-identity-field SDKs writing `device_id` (or `$device:<id>`) into `user_id`.** Analytics SDKs like Mixpanel reuse one identity field before login. Always cross-check cleaned `user_id` against `device_id` and strip `$device:` prefixes *before* deciding whether an event is anonymous and eligible for sign-in stitching.
3. **Include the complete Segment E-commerce & Mobile Tracking Plan vocabulary when normalizing analytics events.** Having `App Opened` instead of `Application Opened`—and missing `Products Searched` and `Product Added`—left `54,903` straightforward `event_name` cells on the table.
4. **Locale number grouping is not always 3-digit groups.** Indian numbering (`1,23,45,678`) uses 2-digit groups before the final 3-digit group; a rigid `\d{1,3}(?:,\d{3})+` regex silently lets Indian-locale formatted IDs slip through untouched.
5. **Pre-submission blind auditing pays off in zero-penalty reliability.** Running a structured 5-stage verification gate (static check, adversarial suite, scale/memory benchmark, blind code audit, regression lock) eliminated every crash path, spurious row, and schema error—securing 1st place on the first submission even with 4 discoverable domain blind spots.

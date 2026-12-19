# Week 11 — The Switchboard

> Reconstructing 1,000,000 noisy multi-generation telecom CDR lines into one clean UTC billing row per mobile-originated call under a 512 MB streaming memory cap.

## Scorecard

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-11` |
| **Shape** | `stream` (Python 3.12 stdlib only) |
| **Rank** | **2 / 8** (Silver, Top 25.0%, +150 pts) |
| **Final Score & Accuracy** | **0.9160** (`91.60%` — `4,462,497 / 4,871,616` points) |
| **Work** | `1.9x median` |
| **Runtime** | `114.701s` (cap: `600s`) |
| **Keys Matched** | `811,936 / 811,936` (`100.00%`) |
| **Spurious / Duplicate Rows** | `10,424` spurious (`-20,848` penalty pts) / `0` duplicate |
| **Submissions** | `2` (`#308`, `#309` — final scored: `#309`, 433 statements) |

---

## 1. Problem Overview

### Domain Story & Input Landscape

A growing telecom carrier merged several acquired networks without retiring their switches, producing a unified 1,000,000-line JSONL Call Detail Record (CDR) feed consumed by downstream billing. The brief encodes several key production realities:

- **Two switch generations** share the same feed:
  - **Older circuit switches (`msc-*`)**: Log 3GPP-style compact local timestamps with offsets (`YYMMDDhhmmss±HHMM`, e.g., `261101170046-0700`), bare digit numbers with no `+` (often BCD-padded or dialed as-is), alphanumeric call IDs (`STL0000231257`), and **split long calls into 15-minute partial records** under the same `call_id`.
  - **Newer session border controllers (`sbc-*`) running 2 live software releases**: Modern release emits UTC ISO 8601 timestamps, E.164 numbers, and integer Q.850 causes; older release emits local-offset timestamps, national/dialed phone formats, text Q.850 cause names, and `billsec`/`billmsec` + `duration` without `connect_time`.
- **Noisy feed composition**: Switches emit records for everything they handle (`MTC`, `SMS`, bridged legs, etc.), not just customer-placed (`MOC`) calls; phones/PBXs inject display formatting, SIP/tel URIs, routing numbers, extensions, and withheld-caller strings; switch restarts replay recent files verbatim (duplicates); mediation appends bookkeeping keys (`collected_at`, `file`, `_seq`, `rating_group`) and scrambles JSON key order.

### Output Grain & Schema

Billing requires **exactly 1 row per customer-placed (`MOC`) call**, keyed by `call_id`, with strict types:

| Column | Type | Nullable | Contract |
| :--- | :--- | :---: | :--- |
| `call_id` | `str` (KEY) | No | Switch's `call_id` as logged; 1 row per unique key (a 2nd row or spurious key costs `-2`). |
| `caller` | `str` | Yes | Strict E.164 (`+` + digits only); 10-digit US numbers prefixed with `+1`; withheld/unusable → `null`. |
| `callee` | `str` | Yes | Strict E.164 by same rules; service codes (`911`, `411`, star codes) → `null`. |
| `connected_at` | `str` | Yes | UTC ISO 8601 seconds precision (`YYYY-MM-DDTHH:MM:SSZ`); never picked up → `null`. |
| `talk_s` | `int` | Yes | Whole seconds from pickup to release across the entire call; never picked up → `0`. |
| `outcome` | `str` (enum) | No | Connected → `completed` regardless of cause; unconnected → `busy` (Q.850 `17`), `missed` (`16`, `18`, `19`), else `failed`. |

### Execution & Scoring Constraints

- **Stream**: 1,000,000 sequential calls to `Handler.process(raw) -> list[dict]`, followed by a single `Handler.finalize() -> list[dict]`.
- **Environment**: Python 3.12, allowlisted standard library modules only, no disk or network I/O.
- **Hard caps**: **512 MB** peak memory, **10 minutes** (`600s`) wall-clock runtime.
- **Scoring**: `+1` exact value (including exact `null`), `0` missed value (`null` when source held a value), `-1` wrong value, `-2` spurious or duplicate row. Score = `points / possible`.

---

## 2. Solution Architecture & Design Rationale

`solution.py` processes each JSONL line in a single streaming pass through parsing, filtering, normalization, bit-packed state merging, and bounded sliding-window eviction:

```mermaid
flowchart TD
    A["Raw JSONL line"] --> B["Parse JSON & fast-path flat dict or flatten_record()"]
    B --> C["Filter record_type & direction (blocklist check)"]
    C -->|"Non-MOC or invalid call_id"| Z["Drop record"]
    C -->|"Accepted call_id"| D{"hash(call_id) in self.emitted?"}
    D -->|"Yes (replay duplicate)"| Z
    D -->|"No"| E["Normalize caller/callee -> int, timestamps -> UTC epoch, cause -> Q.850 int"]
    E --> F["Classify is_long_or_partial (dur >= 600s, missing release/cause, or partial keys)"]
    F --> G["Merge into 206-bit packed int in self.held[call_id]"]
    G --> H{"is_long_or_partial?"}
    H -->|"Yes"| I["Pin call_id in self.pinned until finalize()"]
    H -->|"No"| J["Append call_id to self.q (FIFO window = 32)"]
    J --> K{"len(self.q) > 32?"}
    K -->|"Yes"| L["Pop oldest unpinned call_id -> add hash to self.emitted -> emit build_row()"]
    I --> M["End of stream: finalize() drains remaining self.held"]
```

### Key Design Choices

1. **Multi-format parsing & schema resilience (`parse_timestamp`, `parse_cause`, `flatten_record`)**:
   - `parse_timestamp()` (`solution.py:371–423`) handles standard ISO 8601 (with `Z` or `±HH:MM`/`±HHMM`/`±HH` offsets), 3GPP compact `YYMMDDhhmmss±HHMM` (`COMPACT_YY_RE`) and `YYYYMMDDhhmmss` (`COMPACT_YYYY_RE`), and Unix epoch seconds/milliseconds/microseconds, rejecting sentinel zero/out-of-range dates (`< 2000-01-01` or `> 2100-01-01`).
   - `parse_cause()` (`solution.py:553–596`) handles integer Q.850 codes, SIP-to-Q.850 status translation (`SIP_TO_Q850`), SIP `Reason` strings (`Q.850;cause=17`), and text names (`CAUSE_NAME_MAP`).
   - Flat records containing `"call_id"` without nested dicts bypass `flatten_record()` (`solution.py:666–671`) to avoid redundant dict allocations on the hot path.
2. **Phone normalization (`clean_phone_int`, `solution.py:436–550`)**:
   - Unwraps angle-bracket display names, strips `sip:`/`tel:` URI schemes, drops `@host`, `;params` (such as `;npdi;rn=...` routing numbers and `;user=phone`), `?query`, and trailing `x`/`ext` extensions.
   - Rejects `NON_PHONE_WORDS` (`ANONYMOUS`, `UNKNOWN`, `RESTRICTED`, etc.) and `SERVICE_CODES` (`911`, `411`, star codes).
   - Strips international exit prefixes (`011`, `00`) and PBX trunk prefixes (`8`/`9`), prefixes bare 10-digit NANP numbers with `1`, validates NANP length/N11 rules, and returns the E.164 digits as a plain `int` (saving string object overhead in state).
3. **Partial-record assembly & state merging (`solution.py:953–999`)**:
   - Because legacy circuit switches split long calls into 15-minute (900s) partials that can arrive out of order, records with `connect_ts`/`setup_ts` span `>= 600s`, missing `release_time` or `cause`, or partial indicator keys (`seq`, `segment`, `partial`, etc.) are added to `self.pinned` so they remain in `self.held` until `finalize()`.
   - Merging updates `caller`/`callee` via first-non-null coalescing, `connect_ts = min(p_c, connect_ts)`, `release_ts = max(p_r, release_ts)`, and updates `cause` from the latest-releasing segment — making duplicate partial replays idempotent (never double-counting talk duration).
4. **Memory-bounded streaming via 206-bit state packing & FIFO eviction (`pack_state`, `solution.py:302–332`, `1001–1011`)**:
   - Each held call is packed into a single Python integer (`52b caller | 52b callee | 33b connect_ts | 33b release_ts | 24b dur_s | 12b cause`) rather than a 6-key Python dict with strings.
   - Unpinned short calls stay in a 32-element `deque` (`self.q`) to absorb immediate burst retries/out-of-order pairs, then emit incrementally during `process()`. Once emitted, only `hash(call_id)` is retained in `self.emitted` to drop later switch-restart duplicates (`0` duplicate rows emitted across 1M lines).

### Submission Evolution (`#308` → `#309`)

| Submission | Timestamp (UTC) | Statements | Projected Pace | Projected Memory | Key Change |
| :---: | :--- | :---: | :---: | :---: | :--- |
| **#308** | `2026-11-25 15:36:40` | 351 | `91.2s` / 600s | **`845.1 MB`** / 512 MB | Held every `call_id` as a Python `dict` with E.164 strings until `finalize()` — guaranteed OOM at 1M scale. |
| **#309** | `2026-11-25 15:50:20` | 433 | `98.3s` / 600s | **`69.7 MB`** / 512 MB | Introduced 206-bit `pack_state()`, integer phone representation (`clean_phone_int`), 32-item `deque` incremental eviction + `self.pinned` for partials + `self.emitted` hash set, fast-path flat record bypass, and pre-regex guards. |

That refactor reduced projected memory by **12.1×** (`845.1 MB` → `69.7 MB`), keeping the full 1M-record run well inside the 512 MB ceiling while finishing in `114.701s`.

---

## 3. Scoring & Per-Field Accuracy

Total possible cell points: `811,936 keys × 6 fields = 4,871,616`.

| Field | Possible | Correct (`+1`) | Wrong (`-1`) | Missed (`0`) | Accuracy % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `call_id` | 811,936 | 811,936 | 0 | 0 | **100.00%** |
| `caller` | 811,936 | 789,776 | 1 | 22,159 | **97.27%** |
| `callee` | 811,936 | 759,698 | 15,127 | 37,111 | **93.57%** |
| `connected_at` | 811,936 | 754,217 | 0 | 57,719 | **92.89%** |
| `talk_s` | 811,936 | 754,214 | 57,722 | 0 | **92.89%** |
| `outcome` | 811,936 | 749,145 | 62,791 | 0 | **92.27%** |
| **Total** | **4,871,616** | **4,618,986** | **135,641** | **116,989** | **94.81% raw cells** |

**Exact Score Accounting**:

$$\text{Points} = 4{,}618{,}986 - 135{,}641 - (2 \times 10{,}424\text{ spurious}) = 4{,}462{,}497 \quad\Longrightarrow\quad \frac{4{,}462{,}497}{4{,}871{,}616} = \mathbf{0.9160}$$

Notice the structural signature in the table above:
- `connected_at` had **0 wrong values** (every parsed timestamp converted to UTC accurately), but **57,719 misses**.
- Every missed `connected_at` cascaded directly into **`talk_s` wrong (`57,722`)** and **`outcome` wrong (`62,791`)** — turning a `0`-point miss into two `-1` penalties per affected call!

---

## 4. Hazard Analysis (Post-Reveal)

All 25 hidden dataset hazards from `artifacts/my_status.json`, sorted by handled status and survival rate (lowest survival first):

| Hazard | Rate | Records | Survived % | Handled | Threatens |
| :--- | ---: | ---: | ---: | :---: | :--- |
| `no_connect_time` — Only billsec, no start of talk | 6.0% | 52,363 | **48.5%** | No | `connected_at`, `talk_s`, `outcome` |
| `local_seven` — 7 digit dialing next door | 1.7% | 15,319 | **67.0%** | No | `callee` |
| `national_numbers` — 10 digit national numbers | 17.9% | 161,884 | **81.8%** | No | `caller`, `callee` |
| `local_offset` — Local time with an offset | 17.9% | 161,884 | **81.8%** | No | `connected_at` |
| `trunk_zero` — A (0) in the number | 1.7% | 15,332 | **82.8%** | No | `callee` |
| `filler_f` — An F after the last digit | 5.8% | 43,303 | **83.0%** | No | `caller`, `callee` |
| `cause_forms` — The cause as text | 18.4% | 166,188 | **85.4%** | No | `outcome` |
| `dial_prefix` — 011 or 00 in front | 4.1% | 35,173 | **88.4%** | No | `callee` |
| `other_records` — Other record types | 3.5% | 0\* | **100.0%\*** | No | *(spurious rows: 10,424)* |
| `type_names` — MOC under another name | 3.9% | 31,156 | **91.7%** | Yes | `call_id`, `caller`, `callee`, `connected_at`, `talk_s`, `outcome` |
| `time_forms` — Times in other formats | 4.6% | 40,563 | **92.7%** | Yes | `connected_at`, `talk_s` |
| `cut_off` — Cut off in the middle | 3.7% | 29,327 | **93.6%** | Yes | `outcome` |
| `extensions` — An extension after it | 2.3% | 20,635 | **93.8%** | Yes | `caller`, `callee` |
| `duplicates` — The same record twice | 3.0% | 27,430 | **94.8%** | Yes | *(row uniqueness & talk_s)* |
| `key_order` — Key order changes | 30.0% | 263,262 | **94.9%** | Yes | *(schema parsing)* |
| `extra_fields` — Mediation bookkeeping fields | 10.0% | 91,584 | **94.9%** | Yes | *(schema cleanliness)* |
| `partial_records` — A long call closed in parts | 18.3% | 52,487 | **95.0%** | Yes | *(aggregation & talk_s)* |
| `no_caller` — The calling line withheld | 3.0% | 25,462 | **95.8%** | Yes | `caller` |
| `service_codes` — 911, 411 and star codes | 1.3% | 10,661 | **95.9%** | Yes | `callee` |
| `bare_digits` — Digits with no + | 38.1% | 284,050 | **97.4%** | Yes | `caller`, `callee` |
| `switch_stamp` — Times as YYMMDDhhmmss | 38.1% | 284,050 | **97.4%** | Yes | `connected_at`, `talk_s` |
| `zero_connect` — Zero for a time that never was | 10.2% | 99,262 | **98.0%** | Yes | `connected_at`, `talk_s`, `outcome` |
| `number_dress` — Spaces and brackets | 17.7% | 160,001 | **98.6%** | Yes | `caller`, `callee` |
| `uri_numbers` — SIP and tel addresses | 6.4% | 57,784 | **98.8%** | Yes | `caller`, `callee` |
| `routing_number` — A routing number tacked on | 2.4% | 21,410 | **99.3%** | Yes | `callee` |

*\*`other_records` has `0` expected ground-truth rows, so cell survival is vacuously `100.0%`, but `handled` is `false` because 10,424 non-MOC records leaked through the filter as spurious rows.*

---

### What Went Wrong & Root Causes

Every missed point across the entire 1,000,000-record stream traces to **7 concrete defects** in `solution.py` (which also dragged down the survival rates of 9 co-occurring hazards).

#### Primary Defect 1 — `no_connect_time` (`48.5%` survived, `handled: false`, 52,363 records)
- **Hidden pattern**: The older SBC software release omits `connect_time` and logs `setup_time`, `release_time`, `duration` (ring + talk), and `billsec` or `billmsec` (billed talk time in seconds or milliseconds). Pickup time is `release_time - billsec` (when `billsec > 0`), never `setup_time`.
- **Failure example**:
  ```json
  {"call_id": "e9d6a07e-baa4-fd95", "switch": "sbc-sea-1", "setup_time": "2026-11-01T16:00:16-08:00", "release_time": "2026-11-01T16:01:04-08:00", "billmsec": 30000, "duration": 48, "cause": "NORMAL_CLEARING"}
  ```
  Expected: `connected_at = "2026-11-02T00:00:34Z"`, `talk_s = 30`, `outcome = "completed"`. Got: `connected_at = null`, `talk_s = 0`, `outcome = "missed"`.
- **Root cause in `solution.py`**:
  1. `raw_dur` lookup (`solution.py:892–908`) did not check `billmsec` at all, and placed `"duration"` **before** `"billsec"` in `get_first()` — so `"duration"` (which includes ringing) shadowed `"billsec"`.
  2. `build_row()` (`solution.py:338`) defined `connected = min_c is not None` and never back-calculated `connect_ts = release_ts - bill_s` when `connect_time` was absent and `bill_s > 0`. This single bug caused ~52.4k simultaneous misses on `connected_at` plus `-1` errors on both `talk_s` and `outcome` (~262k points lost!).
- **Fix**: Prioritize `"billsec"` (and `"billmsec"` divided by `1000`) explicitly ahead of `"duration"` (never use `"duration"` as talk time). If `connect_ts is None` and `release_ts is not None` and `bill_s > 0`, compute `connect_ts = release_ts - bill_s`.

#### Primary Defect 2 — `local_seven` (`67.0%` survived, `handled: false`, 15,319 records)
- **Hidden pattern**: Where 7-digit local dialing is allowed, switches log `callee` as dialed (`699 6298`) and infer the area code from the caller's own NANP number.
- **Failure example**:
  ```json
  {"call_id": "498a4d9f-945b-2a03", "caller": "1 (216) 256-5850", "callee": "699 6298", ...}
  ```
  Expected `callee`: `"+12166996298"`. Got: `null`.
- **Root cause in `solution.py`**: `clean_phone_int()` (`solution.py:528–531`) normalized `caller` and `callee` independently and rejected any non-`+` string shorter than 10 digits (`if n_dig < 8` / `if not has_plus and n_dig < 10: return None`).
- **Fix**: Pass the normalized `caller` into callee normalization. When `callee` has exactly 7 digits (no `+` or exit prefix, first digit `2–9`, not an N11 code) and `caller` is an 11-digit NANP number (`1NXX...`), prepend the caller's 4-digit prefix (`1` + 3-digit area code).

#### Primary Defect 3 — `trunk_zero` (`82.8%` survived, `handled: false`, 15,332 records)
- **Hidden pattern**: International numbers often include a domestic trunk prefix in parentheses, e.g., `+49(0)3005326459` or `+44 (0)20 7946 0018`. The bracketed `(0)` must be stripped when a country code is present, whereas Italy (`+39 0...`, unbracketed) keeps its leading `0`.
- **Failure example**:
  ```json
  {"call_id": "be3e823a-4386-6b5d", "callee": "+49(0)3005326459", ...}
  ```
  Expected `callee`: `"+493005326459"`. Got: `"+4903005326459"` (accounted for virtually all `15,127` wrong `callee` cells).
- **Root cause in `solution.py`**: `clean_phone_int()` (`solution.py:509`) stripped punctuation via `re.sub(r"\D", "", s)`, which removed the parentheses while keeping the `0` inside them.
- **Fix**: Before stripping non-digits, strip bracketed trunk zeros following a country code: `s = re.sub(r"\(\s*0\s*\)", "", s)` whenever `has_plus` or an international exit prefix (`011`/`00`) is present.

#### Primary Defect 4 — `filler_f` (`83.0%` survived, `handled: false`, 43,303 records)
- **Hidden pattern**: Circuit switches pack numbers in Binary-Coded Decimal (BCD, 2 digits per byte). An odd digit count leaves a trailing half-byte padded with hex `F` (`13103849186F`), which leaks into the string if the decoder does not trim it.
- **Failure example**:
  ```json
  {"call_id": "DEN0000294609", "switch": "msc-den-1", "caller": "13103849186F", "callee": "14256953664", ...}
  ```
  Expected `caller`: `"+13103849186"`. Got: `null` (accounted for ~22.2k missed `caller`s and ~21.8k missed `callee`s).
- **Root cause in `solution.py`**: `clean_phone_int()` (`solution.py:481`) rejected any string containing an ASCII letter (`if re.search(r"[A-Za-z]", s_nopause): return None`), discarding every BCD-padded circuit-switch number.
- **Fix**: Strip trailing hex filler `F`/`f` after digits (`s = re.sub(r"(?<=\d)[Ff]+$", "", s)`) before running the alphabetic rejection guard.

#### Primary Defect 5 — `cause_forms` (`85.4%` survived, `handled: false`, 166,188 records)
- **Hidden pattern**: Release causes appear as integer Q.850 codes, SIP `Reason` headers (`Q.850;cause=17`), and ITU/FreeSWITCH text cause names (`USER_BUSY`, `NO_USER_RESPONSE`, `NORMAL_CLEARING`, `NORMAL_TEMPORARY_FAILURE`).
- **Failure example** (from `extra_fields`/`zero_connect` on an older SBC record):
  ```json
  {"call_id": "b4240251-8bd8-faff", "switch": "sbc-sea-1", "billsec": 0, "duration": 19, "cause": "NORMAL_TEMPORARY_FAILURE"}
  ```
  Expected `outcome`: `"failed"` (Q.850 `41`). Got: `"missed"` (Q.850 `16`).
- **Root cause in `solution.py`**: Two bugs in `parse_cause()` (`solution.py:202–259`, `591–593`):
  1. `CAUSE_NAME_MAP` lacked `"NORMAL_TEMPORARY_FAILURE": 41`, so execution fell into the substring loop (`for k, v in CAUSE_NAME_MAP.items(): if k in norm: return v`). Because `"NORMAL": 16` was inserted **before** `"TEMPORARY_FAILURE": 41`, `"NORMAL"` matched `"NORMAL_TEMPORARY_FAILURE"` first and misclassified it as Q.850 `16` (`missed`)!
  2. `CAUSE_NAME_MAP` included `"NO_USER_RESPONDING": 18` and `"NO_RESPONSE": 18`, but missed `"NO_USER_RESPONSE": 18`, which returned `None` (`failed` instead of `missed`).
  *(Note: `cause_forms`'s `85.4%` survival was also further depressed by co-occurring `no_connect_time` on older SBC records.)*
- **Fix**: Populate the full ITU Q.850 / FreeSWITCH cause name table (including `NORMAL_TEMPORARY_FAILURE: 41`, `NO_USER_RESPONSE: 18`, `ORIGINATOR_CANCEL: 16`, etc.) and remove greedy unordered substring matching — or sort substring keys longest-first and exclude ambiguous tokens like `"NORMAL"`.

#### Primary Defect 6 — `other_records` (`handled: false`, 3.5% stream rate → `10,424` spurious rows, `-20,848` pts)
- **Hidden pattern**: Switches log inbound calls (`MTC`), texts (`SMS-MO`, `SMS-MT`, `moSMSRecord`), and bridged far legs in the same feed; only `record_type` separates them from customer-placed `MOC` calls.
- **Root cause in `solution.py`**: `Handler.process()` (`solution.py:691–715`) used a **blocklist with default-allow semantics** (`if rt_norm in NON_MOC_TYPES: return []`, followed by a small substring loop). Any non-MOC record type whose normalized name wasn't listed — such as bridged far-leg identifiers or unmapped terminating labels like `mobileTerminatedCall` — fell through and emitted a spurious billing row (`10,424` rows × `-2` = `-20,848` pts).
- **Fix**: Invert the filter to a **strict allowlist** of verified originating voice call types (`MOC`, `moCallRecord`, `mobileOriginatedCall`, etc.) and drop all unknown `record_type` values (and explicitly reject anything containing `SMS`/`MT`/`TERM`/`BRIDGE`).

#### Primary Defect 7 — `time_forms` (`92.7%` survived, `handled: true`, 40,563 records)
- **Hidden pattern**: SBCs export timestamps as epoch seconds/ms, fractional or compact ISO 8601, or SIP/HTTP `Date` headers in RFC 2822 format (`Mon, 02 Nov 2026 00:00:24 GMT`).
- **Failure mechanism**: `parse_timestamp()` (`solution.py:371–423`) parsed ISO 8601, compact `YYMMDDhhmmss`/`YYYYMMDDhhmmss`, and numeric epochs, but had **no RFC 2822 / HTTP-date parser**. Every connected call using `"Mon, 02 Nov 2026 00:00:24 GMT"` returned `connect_ts = None`, explaining the remaining `~5,356` `connected_at` misses (`57,719 - 52,363` from `no_connect_time`) and cascading into wrong `talk_s` and `outcome`.
- **Fix**: Add a fallback parser in `parse_timestamp()` using stdlib `datetime.datetime.strptime(s, "%a, %d %b %Y %H:%M:%S %Z")` (or regex matching RFC 2822 day/month/year/time + `GMT`/`±HHMM` offset) to convert directly to UTC epoch seconds.

---

#### Co-occurring / Collateral Hazards (`handled: false` or `< 95%` survival)

The grader computes each hazard's `survived_pct` across **all 6 columns** of every record carrying that hazard. Consequently, 9 hazards whose own parsing logic worked cleanly still dropped below 95% (and 3 were flagged `handled: false`) purely due to co-occurrence with the older SBC release's `no_connect_time`, `cause_forms`, or circuit-switch `filler_f`:

| Hazard | Survived % | Handled | Failure Example & Collateral Cause |
| :--- | :---: | :---: | :--- |
| `national_numbers` | 81.8% | No | Exact 1:1 co-occurrence (`161,884` records) with older SBC release (`local_offset` + `no_connect_time` + `cause_forms`). On example `e9d6a07e-baa4-fd95`, `caller` (`"1 (503) 913-7711"` → `+15039137711`) and `callee` (`"18576300556"` → `+18576300556`) both parsed cleanly; failure was `connected_at` (`billmsec: 30000`). |
| `local_offset` | 81.8% | No | Identical `161,884` record cohort as `national_numbers`. `connected_at` had **0 wrong values** across all 811,936 calls, confirming offset-to-UTC math was 100% accurate; drop was solely from co-occurring `no_connect_time` (`e9d6a07e-baa4-fd95`). |
| `dial_prefix` | 88.4% | No | On example `829b166f-ab0b-a763` (`callee: "011498901712779"`), `clean_phone_int()` correctly returned `+498901712779`; failure was co-occurring `billsec: 30` without `connect_time`. |
| `type_names` | 91.7% | Yes | On example `DEN0000294609` (`record_type: "moc"`, `caller: "13103849186F"`), `moc` passed and `filler_f` nulled `caller`. **Caveat**: `moCallRecord` and `mobileOriginatedCall` only passed via the default-allow fallback and must be added explicitly when switching to a strict MOC allowlist. |
| `cut_off` | 93.6% | Yes | `build_row()` correctly emitted `outcome = "completed"` whenever `connected` was true (`win` example `STL0000365880`, `cause: 31`), but on older SBC cut-offs with `billsec` (`187f2b92-8e58-c584`, `billsec: 219`, `cause: "DESTINATION_OUT_OF_ORDER"`), missing `connect_time` broke `connected`. |
| `extensions` | 93.8% | Yes | On example `7b133981-7528-7d9f` (`callee: "310-598-1020 x1924"`), `clean_phone_int()` stripped `x1924` → `+13105981020`; failure was co-occurring `billsec: 30`. |
| `duplicates` | 94.8% | Yes | **0 duplicate rows emitted** across 27,430 replayed records; example `a06ccc54-f749-0960` failed only on co-occurring `billsec: 50`. |
| `key_order` | 94.9% | Yes | JSON dict parsing is inherently order-independent; example `e9d6a07e-baa4-fd95` failed on co-occurring `billmsec: 30000`. |
| `extra_fields` | 94.9% | Yes | Bookkeeping keys (`_seq`, `rating_group`, `collected_at`, `file`) were cleanly ignored; example `b4240251-8bd8-faff` failed on co-occurring `cause: "NORMAL_TEMPORARY_FAILURE"`. |

---

### What Worked Well

- **Zero-collision key matching & deduplication (`keys_matched: 811,936 / 811,936`, `rows_duplicate: 0`)**: Every true `MOC` call was emitted exactly once. Combining the 32-item sliding window with `self.emitted` hash tracking cleanly suppressed switch-restart file replays (`duplicates`) without breaching memory.
- **15-minute partial CDR assembly (`partial_records`, `95.0%` survived, 52,487 records)**: Pinning partial/long calls via duration heuristics and `seq`/`partial` keys and aggregating with `min(connect_ts)` / `max(release_ts)` handled out-of-order and duplicated partial segments cleanly (its only 5% loss was collateral `filler_f`).
- **SIP/tel URIs & LNP routing numbers (`uri_numbers` `98.8%`, `routing_number` `99.3%`)**: Stripping `<...>`, `sip:`/`tel:`, `@host`, and `;npdi;rn=...` before digit extraction handled 79,194 IP/ported records with near-perfect precision.
- **Phone formatting & bare circuit-switch digits (`number_dress` `98.6%`, `bare_digits` `97.4%`, `switch_stamp` `97.4%`)**: Compact 3GPP timestamps (`YYMMDDhhmmss±HHMM`) and bare/dressed phone numbers achieved `0` wrong `connected_at` cells across 811,936 rows.
- **Sentinel timestamps & null semantics (`zero_connect` `98.0%`, `no_caller` `95.8%`, `service_codes` `95.9%`)**: Rejecting pre-2000/zero sentinel timestamps (`0000-00-00T00:00:00Z`, epoch `0`, `""`), withheld-caller strings (`UNKNOWN`, `anonymous`, `sip:anonymous@anonymous.invalid`), and switch service codes (`911`, `*611`) captured `+1` exact-null credit cleanly.
- **Memory architecture (`69.7 MB` projected vs `512 MB` cap)**: Bit-packing call state into a single 206-bit `int` and evicting settled calls incrementally prevented the guaranteed OOM that Submission `#308` (`845.1 MB`) would have hit.

---

## 5. Key Takeaways

1. **Use strict allowlists — never blocklists — for record-type filtering.** Default-allowing unknown `record_type` values let 10,424 non-MOC records (bridged legs / unmapped terminating types) leak into billing at `-2` points each. When the contract specifies one entity type ("customer-placed `MOC` calls"), allowlist its canonical/standard synonyms (`MOC`, `moCallRecord`, `mobileOriginatedCall`) and drop everything else.
2. **Derive missing primary timestamps from secondary billing metrics — and mind field precedence.** In telecom/event logs, older releases frequently omit `connect_time` when `release_time` + `billsec`/`billmsec` are present. Never let total `duration` (which includes ringing/setup) shadow `billsec`, and always check for millisecond variants (`billmsec`).
3. **Never use unordered substring matching on enum/cause lookup tables.** A single short key (`"NORMAL": 16`) ahead of `"TEMPORARY_FAILURE": 41` silently hijacked `"NORMAL_TEMPORARY_FAILURE"` into `"missed"` instead of `"failed"`. Always resolve exact normalized keys against a complete standard dictionary first, and if fuzzy fallback is needed, match longest-key-first and exclude ambiguous single words.
4. **Know domain-specific wire encodings before writing strict character filters.** Telecom CDRs have well-known domain quirks: BCD hex-`F` digit padding (`13103849186F`), bracketed international trunk zeros (`+49(0)...` vs Italy `+39 0...`), 7-digit local dialing inheriting the caller's area code, and RFC 2822 SIP `Date` headers (`Mon, 02 Nov 2026 ... GMT`). Checking domain standards (3GPP TS 32.298, E.164, RFC 3261, ITU Q.850) up front prevents high-volume blind spots.
5. **Design for streaming memory bounds from day one — bit-packing + bounded eviction pays 12×.** Holding 800k+ Python dicts in RAM easily blows past 512 MB (`845.1 MB` in `#308`). Packing numeric/timestamp state into a single Python `int`, evicting settled keys through a bounded `deque`, and keeping only pinned partials + compact emitted-key hashes cut memory by 12× (`69.7 MB` in `#309`) with zero accuracy loss.

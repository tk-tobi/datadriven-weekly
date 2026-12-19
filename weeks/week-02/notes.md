# Week 02 — The Manifest

*A launch weekend is 10 days out and the delivery team needs to know what is ready to play. The only record is a feed nobody has read in 6 years.*

> **Platform Status:** ⬜ **Not solved on DataDriven Weekly** — Archived for future offline practice (week already revealed; no platform submission).

## Scorecard

| Metric | Value |
| --- | --- |
| **Week ID** | `week-2` |
| **Shape** | `stream` |
| **Solved on Platform** | No (`submitted: false`) |
| **Platform Status** | Revealed |
| **Hazard Classes** | `22` |
| **Data Scale / Cadence** | `1,000,000` JSONL stream lines (ordered, 1 `process(raw)` call per line) |
| **Runtime Cap** | `600s` (10 minutes) |

---

## 1. Problem Overview

### Domain Story
You are a data engineer at a video streaming service where every title is encoded into multiple quality levels ("renditions") and logged as 1 JSON line per rendition since 2020. Ahead of a launch weekend, the delivery team needs 1 clean row per rendition to decide what to cache near viewers. Over 6 years without a single owner, 3 different encoding tools wrote to the feed in turn with different naming conventions, re-encodes left old lines behind, replayed jobs re-emitted batches, and lines were written by a logger rather than a serializer.

### Input Contract
- **Format:** 1,000,000 ordered JSONL lines fed one at a time to `Handler.process(raw: str) -> list[dict]`, followed by a single `Handler.finalize() -> list[dict]` call at stream end.
- **Documented Source Fields:**
  - `title_id` (`string`): `T-#######`
  - `variant` (`string`): `240p | 360p | 480p | 720p | 1080p | 2160p`
  - `codec` (`string`): `h264 | h265 | av1 | vp9`
  - `bitrate` (`integer`): kbps, may be `null`
  - `duration` (`number`): seconds, may be `null`
  - `packaged` (`string`): ISO 8601, UTC
- **Bookkeeping Extras:** `packager`, `ingested_at`, `_batch`, and other feed extras must be ignored.

### Output Grain & Schema
- **Grain:** 1 row per `(title_id, rendition)`. Latest `packaged_at` wins for a rendition. Every emitted row must be a Python `dict` with exact keys below and strict types.

| Column | Type (`SQL`) | Nullability / Key | Rules & Formatting |
| --- | --- | --- | --- |
| `title_id` | `text` (`TEXT`) | **KEY**, NOT NULL | `T-#######`, uppercase, trimmed. Must be `str`. Duplicate key costs `-2`. |
| `rendition` | `text` (`TEXT`) | **KEY**, NOT NULL | One of `240p`, `360p`, `480p`, `720p`, `1080p`, `2160p`. Named by width (`1920` wide is `1080p`). Must be `str`. |
| `codec` | `enum` (`TEXT`) | Nullable | One of `h264`, `h265`, `av1`, `vp9`. `h264` is AVC, `h265` is HEVC. Anything else is `null`. |
| `bitrate_kbps` | `int` (`INTEGER`) | Nullable | Whole integer in kbps (`int`, not string `"4"`). `null` if no usable value. |
| `duration_s` | `numeric` (`NUMERIC`, scale 3) | Nullable | String formatted to exactly 3 decimal places (`89` and `"89.0"` are wrong). `null` if no usable value. |
| `packaged_at` | `timestamp` (`TIMESTAMP`) | Nullable | ISO 8601 in UTC, seconds precision (naive timestamps default to UTC). `null` if no usable value. |

### Execution Constraints
- **Runtime & Environment:** Python 3.12, standard library only, no network, no file I/O. Runtime cap of `600s` (10 minutes) for the full 1,000,000-line stream. An unhandled exception terminates the run (rows already emitted still count).
- **Allowed Imports:** `collections`, `csv`, `dataclasses`, `datetime`, `decimal`, `enum`, `functools`, `hashlib`, `html`, `itertools`, `json`, `math`, `re`, `string`, `time`, `typing`, `unicodedata`, `zoneinfo`.
- **Scoring:** `+1` per right value (including right `null`), `0` for `null` where source held a value, `-1` for wrong value, `-2` for an extra or duplicate-key row (the last row for a key is scored). Accuracy first; ties broken by less work per record.

---

## 2. Domain Clues & Anticipated Hazards

- **Three generations of encoding tools:** Different encoders over 6 years likely introduced renamed/aliased keys, schema drift, and divergent codec names (`AVC` → `h264`, `HEVC` → `h265`, `avc1`, `hev1`/`hvc1`, `x264`/`x265`, `av01`, `vp09`, etc.).
- **Ad-hoc quality level naming:** *"Quality levels were named by whoever set them up"* and *"Named by width: 1920 wide is 1080p"* point to resolution strings (`1920x1080`, `3840x2160`), width-only values (`1920`, `1280`), marketing labels (`4K`, `UHD`, `FHD`, `HD`, `SD`), and casing/whitespace variants (`"720P"`).
- **Re-encodes and job replays:** Tool migrations re-encoded titles while keeping old lines, and replayed jobs re-emit batches. Deduplication must compare normalized `packaged_at` timestamps so the latest `packaged_at` wins rather than blindly keeping the last line seen.
- **Logger output instead of a serializer:** *"Lines are written by a logger, not a serializer"* signals corrupted/truncated JSON, log-level prefixes or non-JSON lines, whitespace/casing noise (`" t-0104553 "`, `" h264"`), and stringified numeric fields (`"943"`, `"10186.240"`).
- **Mixed timestamp representations:** Sample lines already include ISO 8601 strings alongside both integer (`1744243442`) and stringified (`"1737279187"`) Unix epochs; expect millisecond epochs, non-UTC offsets, and naive timestamps (which default to UTC).
- **Job close lines & bounded streaming state:** *"Each output logs under its job; the job's close line comes last"* hints at non-rendition job-close/control records that must not emit spurious rows (`-2` penalty), and potentially a natural boundary for flushing completed jobs to keep memory lean.
- **Strict output typing & precision:** `bitrate_kbps` must be a Python `int`, `duration_s` must be a `str` with exactly 3 decimal places (watch out for float rounding vs `Decimal` and millisecond/formatted duration inputs), and extra bookkeeping keys must be stripped.

---

## 3. Solution Status

`solution.py` currently contains only the unmodified starter template from `challenge.json`, and no submission was made on DataDriven Weekly before the week froze and revealed.

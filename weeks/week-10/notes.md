# Week 10 — The Ceiling

*Every airport on earth reports its weather in a code built for teletypes. An airline needs 4 days of it as a table.*

> **Platform Status:** ⬜ **Not solved on DataDriven Weekly** — Archived for future offline practice (week already revealed; no platform submission).

## Scorecard

| Metric | Value |
| --- | --- |
| **Week ID** | `week-10` |
| **Shape** | `stream` |
| **Solved on Platform** | No (`submitted: false`) |
| **Platform Status** | Revealed |
| **Hazard Classes** | `30` |
| **Data Scale / Cadence** | `1,000,000` JSONL stream lines (ordered, 1 `process(raw)` call per line) |
| **Runtime Cap** | `600s` (10 minutes) |

---

## 1. Problem Overview

### Domain Story
You are a data engineer at an airline where dispatch needs 1 clean row per hourly airport weather report (`METAR` / `SPECI`) across 4 days around New Year (`2025-12-30` to `2026-01-02`) to analyze holiday delays. Weather collectors log each report as a JSON line from telecom circuits and public archives, concatenated airport-file by airport-file. Write a streaming Python `Handler` that parses, normalizes, and deduplicates the feed into the dispatch table.

### Input Contract
- **Format:** 1,000,000 ordered JSONL lines fed one at a time to `Handler.process(raw: str) -> list[dict]`, followed by `Handler.finalize() -> list[dict]`.
- **Documented Source Fields:**
  - `received_at` (`string`): ISO 8601, UTC — when the collector logged the line.
  - `feed` (`string`): Collector identifier (e.g., `usa-3`, `eur-2`, `usa-1`).
  - `report` (`string`): 1 `METAR` or `SPECI` weather report.
- **Bookkeeping Extras:** `received_at`, `feed`, `circuit`, and other collector metadata are bookkeeping.

### Output Grain & Schema
- **Grain:** 1 row per `(station, observed_at)`. When an airport reports the same observation time again, the copy logged last stands. Every emitted row must be a Python `dict` with exact keys below and strict types.

| Column | Type (`SQL`) | Nullability / Key | Rules & Formatting |
| --- | --- | --- | --- |
| `station` | `text` (`TEXT`) | **KEY**, NOT NULL | 4-letter ICAO airport code, as given by the report. Must be `str`. Duplicate key costs `-2`. |
| `observed_at` | `text` (`TEXT`) | **KEY**, NOT NULL | Observation instant in UTC formatted `YYYY-MM-DDTHH:MM:SSZ` (e.g., `2025-12-31T18:51:00Z`). Must be `str`. |
| `wind_kt` | `int` (`INTEGER`) | Nullable | Mean wind speed to the nearest knot (`int`, not string `"4"`). Gusts (`G22`) are not the mean. `null` if unusable. |
| `visibility_m` | `int` (`INTEGER`) | Nullable | Visibility to the nearest meter, capped at `9999` (`1 SM = 1609.344 m`). Must be `int`. `null` if unusable. |
| `ceiling_ft` | `int` (`INTEGER`) | Nullable | Feet up to lowest cloud layer covering > half the sky (`BKN`, `OVC`), or vertical visibility (`VV`) for an obscured sky. Must be `int`. `null` if no ceiling / clear / unusable. |
| `temp_c` | `numeric` (`NUMERIC`, scale 1) | Nullable | Air temperature in Celsius as a string with exactly 1 decimal place (`"19.4"`, `"5.0"`). Use tenths precision when stated (e.g., `RMK` `T`-group). `null` if unusable. |
| `altimeter_hpa` | `numeric` (`NUMERIC`, scale 1) | Nullable | Altimeter setting in hPa rounded to 1 decimal place as a string (`1 inHg = 33.8639 hPa`). `null` if unusable. |

### Execution Constraints
- **Runtime & Memory Caps:** Python 3.12, stdlib only, no network, no files. Runtime cap of `600s` (10 minutes) and **512 MB memory limit** (exceeding memory stops the run and scores like a crash).
- **Allowed Imports:** `collections`, `csv`, `dataclasses`, `datetime`, `decimal`, `enum`, `functools`, `hashlib`, `html`, `itertools`, `json`, `math`, `re`, `string`, `time`, `typing`, `unicodedata`, `zoneinfo`.
- **Scoring:** `+1` per right value (including right `null`), `0` for `null` where source held a value, `-1` for wrong value, `-2` for an extra or duplicate-key row (the last row for a key is scored). Accuracy first; ties broken by less work per record.

---

## 2. Domain Clues & Anticipated Hazards

- **New Year month/year rollover from day-only timestamps:** *"A report states its day of the month and its time, never the month"* (`DDHHMMZ`), combined with a 4-day window spanning New Year (`Dec 30`–`Jan 2`) and *"An airport that loses its link sends what it missed when it returns."* A `312351Z` report received on `2026-01-01` (or `010000Z` logged seconds early on `2025-12-31`) must resolve to the correct year and month relative to `received_at`.
- **Multi-line wrapped circuit reports:** *"A collector reads its circuit a line at a time; a long report takes 2."* Continuation lines must be buffered and reassembled with their preceding header line (using `=` terminators / feed context) rather than discarded or misparsed as standalone records.
- **International METAR dialect variations:** *"Each country's weather service writes the code with its own habits"* — handle wind in `KT`, `MPS` (m/s), and `KMH`, variable/calm winds (`VRB`, `00000KT`); visibility in meters (`4500`, `9999`, `CAVOK` → `9999` + no ceiling) vs statute miles (`10SM`, fractional `1 1/2SM`, `1/2SM`, `M1/4SM`, `P6SM`); altimeter in hPa (`Q1016`) vs inches of mercury (`A3034`); and optional `METAR`/`SPECI`/`COR`/`AUTO` tokens (sample `KATL` omits `METAR`).
- **Hand-typed temperatures and `RMK` tenths:** *"Small airports type the report by hand. How many ways to write minus 5?"* Expect `M05`, `M5`, `-05`, `-5`, Unicode minus `−5`, missing `//`, plus North American `RMK` exact-tenths groups (`T01940140` → `19.4`, `T1052...` → `-5.2`) taking precedence over integer `TT/DD`.
- **Legacy relay format & archive/circuit noise:** *"An older relay covers some airports in a format of its own"* and *"Some collectors read a circuit, some a public archive; each logs all it is sent"* warn of non-standard/legacy report formats, `TAF` forecasts, `NIL` reports, archive headers, trailing `=` or maintenance `$` symbols, and non-report circuit chatter.
- **Corrections, duplicates & station-grouped flushing for 512 MB cap:** *"The log is each airport's file for the same 4 days, one after another"* and *"Observers fix a report by sending it again"* ("copy logged last stands") mean duplicate `(station, observed_at)` reports must be deduplicated cleanly while leveraging per-airport locality (or compact state) to stay well under 512 MB across 1,000,000 lines.

---

## 3. Solution Status

`solution.py` currently contains only the unmodified starter template from `challenge.json`, and no submission was made on DataDriven Weekly before the week froze and revealed.

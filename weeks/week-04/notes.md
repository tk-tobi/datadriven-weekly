# Week 04 — The Interface

*A hospital's lab results arrive as HL7 messages, a text format older than the web. The quality team needs 1 clean row per result.*

> **Platform Status:** ⬜ **Not solved on DataDriven Weekly** — Archived for future offline practice (week already revealed; no platform submission).

## Scorecard

| Metric | Value |
| --- | --- |
| **Week ID** | `week-4` |
| **Shape** | `stream` |
| **Solved on Platform** | No (`submitted: false`) |
| **Platform Status** | Revealed |
| **Hazard Classes** | `40` |
| **Data Scale / Cadence** | `1,000,000` JSONL stream lines (ordered, 1 `process(raw)` call per line) |
| **Runtime Cap** | `600s` (10 minutes) |

---

## 1. Problem Overview

### Domain Story
You are a data engineer at a hospital receiving clinical lab results as HL7 v2 messages (1 result per message, pipe-delimited segments separated by `\r`, filed under the specimen's accession number) over two separate interface links: the hospital's internal lab (`lis-results`) and an outside reference lab (`reflab-results`). An interface engine logs every message as 1 JSON line alongside acknowledgements, notes, and test runs. The quality team needs 1 clean row per `(accession, test)` from that log.

### Input Contract
- **Format:** 1,000,000 ordered JSONL lines fed one at a time to `Handler.process(raw: str) -> list[dict]`, followed by `Handler.finalize() -> list[dict]`.
- **Documented Source Fields:**
  - `received_at` (`string`): ISO 8601, UTC — when the interface engine logged the message.
  - `connection` (`string`): `lis-results` or `reflab-results`.
  - `message` (`string`): HL7 v2.5.1 `ORU^R01` (sample also shows v2.3 from `reflab-results`), 1 result, segments separated by `\r`.
- **Bookkeeping Extras:** `received_at`, `connection`, `direction`, `ack`, `_seq`, and other engine extras are bookkeeping.

### Output Grain & Schema
- **Grain:** 1 row per `(accession, test)`, production messages only (`MSH-11 = P`). Every emitted row must be a Python `dict` with exact keys below and strict types.

| Column | Type (`SQL`) | Nullability / Key | Rules & Formatting |
| --- | --- | --- | --- |
| `accession` | `text` (`TEXT`) | **KEY**, NOT NULL | 1st component of `OBR-3`, uppercase, trimmed. Production messages only (`MSH-11 = P`). Must be `str`. |
| `test` | `enum` (`TEXT`) | **KEY**, NOT NULL | From `OBX-3`. One of `glucose`, `sodium`, `potassium`, `creatinine`, `hemoglobin`, `wbc` (LOINC: `2345-7`, `2951-2`, `2823-3`, `2160-0`, `718-7`, `6690-2`; Local: `GLU`, `NA`, `K`, `CREAT`, `HGB`, `WBC`). Other codes/tests excluded. |
| `patient_id` | `text` (`TEXT`) | Nullable | 8-digit MR number issued by `HOSP` (`PID-3` or `PID-2`). A merge keeps the `PID` number and retires the one in `MRG`. Must be `str`. |
| `value` | `numeric` (`NUMERIC`, scale 2) | Nullable | String with exactly 2 decimal places (`89` and `"89.0"` are wrong). `null` if below/above reportable range or posted in error (`OBX-11 = W`). |
| `unit` | `text` (`TEXT`) | Nullable | UCUM as the lab writes it: `mg/dL`, `mmol/L`, `g/dL`, `10*3/uL`. Bench aliases: `K/uL` → `10*3/uL`, `mEq/L` → `mmol/L`; `^` often used for powers on the bench. Must be `str`. |
| `observed_at` | `timestamp` (`TIMESTAMP`) | Nullable | Specimen collection time (`OBR-7`), ISO 8601 in UTC, seconds precision. Naive times are sender's local time (hospital = US Eastern, reference lab = US Central). |
| `status` | `enum` (`TEXT`) | Nullable | `OBX-11`, else `OBR-25`: `F` → `final`, `P` → `preliminary`, `C` → `corrected`. `U` makes the last value sent `final`. Anything else is `null`. |

### Execution Constraints
- **Runtime & Memory Caps:** Python 3.12, stdlib only, no network, no files. Runtime cap of `600s` (10 minutes) and **512 MB memory limit** (exceeding memory stops the run and scores like a crash).
- **Allowed Imports:** `collections`, `csv`, `dataclasses`, `datetime`, `decimal`, `enum`, `functools`, `hashlib`, `html`, `itertools`, `json`, `math`, `re`, `string`, `time`, `typing`, `unicodedata`, `zoneinfo`.
- **Scoring:** `+1` per right value (including right `null`), `0` for `null` where source held a value, `-1` for wrong value, `-2` for an extra or duplicate-key row (the last row for a key is scored). Accuracy first; ties broken by less work per record.

---

## 2. Domain Clues & Anticipated Hazards

- **Double-layer escaping:** *"2 layers write the log in turn, and each escapes what it gets"* warns of double-escaped JSON strings/backslashes and HL7 escape sequences (`\F\`, `\S\`, `\T\`, `\R\`, `\E\`) that must be unescaped in the right order without corrupting delimiters.
- **Non-result and non-production traffic in the same log:** The engine logs `ACK` acknowledgements, `NTE` notes, custom `ZLB`/other Z-segments, non-production test messages (`MSH-11 != P`), non-target lab tests, and ADT patient-merge messages (`MRG` segments).
- **Patient index lag and MRN merges:** *"The lab keeps its own patient index, days behind registration"* and *"A merge keeps the PID number and retires the one in MRG"* imply `ADT^A40`-style merges arriving before or *after* lab results, plus `PID-3` repeating identifiers (`~`) with multiple assigning authorities where only the `HOSP`/`MR` 8-digit ID (or `PID-2` fallback) counts.
- **Result lifecycle and precedence rules:** Results are emitted when entered and again when verified or amended. Precedence is `corrected (C) > final (F) > entered-in-error (W) > preliminary (P)`. `W` nullifies `value`, while `U` (results status change to final without retransmitting value) promotes the previously sent value to `final`.
- **Retries and truncated messages:** *"A sender that hears no acknowledgement sends again"* produces duplicate transmissions; *"Some lines end before their message does"* signals truncated JSON lines or cut-off HL7 messages that must never raise uncaught exceptions.
- **Timezone and DST ambiguity:** Naive HL7 timestamps (without `-0400`/`-0500`) must be localized using the sender's timezone (`America/New_York` for hospital LIS, `America/Chicago` for reference lab) via `zoneinfo`, then converted to UTC.
- **Bench-typed units colliding with HL7 syntax:** *"Units are typed on the bench, where `^` often means a power"* means a literal `10^3/uL` inside `OBX-6` gets split on the HL7 component separator `^` unless reconstructed (`10*3/uL`), alongside aliases `K/uL` and `mEq/L`.
- **Out-of-range values and strict 512 MB ceiling:** Reportable-range inequality values (e.g., `<0.10`, `>500`) must map to `null`. Holding 1,000,000 results in Python dicts without compact storage or careful state design risks blowing the 512 MB cap (especially while supporting late merges and status updates).

---

## 3. Solution Status

`solution.py` currently contains only the unmodified starter template from `challenge.json`, and no submission was made on DataDriven Weekly before the week froze and revealed.

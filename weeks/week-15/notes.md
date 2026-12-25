# week-15 (The Span): Notes

- **Week ID:** `week-15`
- **Shape:** `stream`
- **Status:** Open. Freezes Sun 27 Dec 2026, 16:00 UTC. Latest submission: #362, 23 Dec 2026, 13:02 UTC (replaces #361). Sanity check: #362 `timeout`, #361 `ok` (see below).
- **Brief source:** `weekly_challenge` and `weekly_challenge_text`, fetched 23 Dec 2026.

## Contract Summary

- **Input:** 1,000,000 lines, 1 JSON span each as documented: ids as hex, times as Unix ns text, OTLP `kind` and `status_code`. Logs and metrics share the pipeline.
- **Output grain / PK:** 1 row per `span_id`. A spurious or second row costs 2.
- **Limits:** 600 s, 512 MB, Python 3.12, 18 allowed standard library modules.

## Hazard Matrix

| Clue in the brief | Hazard | Handling |
| :--- | :--- | :--- |
| "each library prints bytes its own way" | Upper case, `0x`, separators, dropped leading zeros, signed or unsigned decimal, base64, byte lists | `_id` |
| "A 64 bit trace id is padded" | Short trace ids; the upper half in its own field (`traceIdHigh`, `_dd.p.tid`) | `_trace` |
| "every time of a span in 1 unit" | A bare `duration` is in the unit of that span's start | `_times`, `_duration` |
| "a stopwatch and never log its end" | No `end_time`, only a duration | `_times` |
| "Cut to the whole second, never rounded" | Float seconds | `parse_float=Decimal`, integer ns |
| "reported when it starts and again when it ends" | Start and end reports in either order | rank in `_store` |
| "A batch that times out is sent again" | Retries, including of a report already replaced | `_replaced` |
| "both sides of a call log 1 span id" | Zipkin shared spans; SERVER wins in either order | rank in `_store` |
| "states no kind is INTERNAL" | Missing, 0 or unspecified kind; `span.kind` tag; Zipkin 1 `sr`/`cs` marks | `_kind`, `_annotations` |
| "the status decides" | A 404 with an error tag on a SERVER is no failure; a 5xx with status OK is | `_error` |
| "the library's own mark" | OTLP 2, `error` tag (Zipkin: by presence), Datadog `error: 1`, X-Ray `fault` | `_error` |
| "The cluster checks every service" | Probe routes and agents; the start report may not show the route yet | `_is_health`, `_done` |
| "Logs and metrics travel through the same pipeline" | Log lines carry real trace and span ids | `_is_span` |
| "Each team wrote its own adapter" | Native key names, tag lists, nested bags, envelopes | slot tables, `_read_attrs`, `_unwrap` |

## Design Decisions

- **State:** 1 packed int per span (about 260 bits). Rank order: SERVER side, then ended, then whole line, then latest.
- **Memory:** ended spans leave through a FIFO window of 300,000 distinct spans. Running spans stay until `finalize()`.
- **Merging:** a report fills only what a report of the same side left out. Nothing crosses from CLIENT to SERVER.

## Assumptions to Revisit

The brief does not settle these. Each is a guess that can cost points.

- `service` is lower cased, and `unknown_service[:process]` counts as no value.
- A duration of 0 with no end means still running, except in millisecond clocks.
- With a textual start and a bare numeric duration, the unit comes from the digits printed.
- An unknown kind such as `9` is null, not INTERNAL.
- Child spans of a health check keep their rows.
- A truncated line still yields a row when its span id and start survive.

## Verification

| Stage | Result |
| :--- | :--- |
| 1. Contract and static gate | `weekly_check`: accepted, 0 problems, `looks_resilient`, 0 findings. `weekly_run_sample`: 70 of 70 cells, score 1.0 |
| 2. Hazard suite | `test_solution.py` passes |
| 3. Scale | #362 version, Python 3.12: 1,000,126 synthetic dirty lines, 21.7 s, 252 MB peak, all 834,059 rows exact. Current version, Python 3.13: 1,000,123 lines, 23.3 s, 252 MB peak, all 833,853 rows exact |
| 4. Audit | Before #361: self-review only. After #361: brief clues probed against the code, 6 defects fixed with regression tests (below). Same author, so not independent |
| 5. Regression lock | 247 tests, `weekly_check` and `weekly_run_sample` and the 1M-line run pass on the current `solution.py` |

The synthetic stream only holds hazards already guessed at, so its exact match says nothing about unknown ones.

### Fixed after submission #361

Resubmitted as #362. The code of both submissions is in `artifacts/my_status.json`.

- A start report with a placeholder duration of 0, resent after the end, replaced the real duration.
- Log lines with a logger name but no known message key became rows.
- Metric points with `start_time` and span ids became rows.
- Zipkin `shared: true` without a kind was INTERNAL, not SERVER.
- An HTTP status of 0 hid a usable status under the other key.
- `resource` given as a bare attribute list lost the service name.

### Fixed after submission #362

Not resubmitted yet.

- A `kind` such as `1E+999999` stalled the run while Python expanded it to an integer.

Left alone: `/orders/health` is kept as traffic, since `/products/health` could be a store page.

### Platform sanity check (read 25 Dec 2026, 06:25 UTC)

| Submission | Status | Records in | Runtime | Other |
| :--- | :--- | ---: | ---: | :--- |
| #361 | `ok` | 300 | 0.186 s | 300 rows, projected 4.4 s and 504 MB (cap 512 MB) for the full stream |
| #362 | `timeout` | 0 | 86.2 s | "runtime cap reached" |

Cause of the #362 timeout: not found. No change between #361 and #362 adds a loop, and the `kind` hang is in both. Locally, 40 synthetic runs of 300 records take at most 0.014 s on either version. The platform's own 10-line sample run finishes in about 1 s with the #362 code. A stalled sandbox fits, but is not proven.

The 504 MB is the platform's projection from 300 records. The local 1M-line run peaks at 252 MB because ended spans leave through the window.

## Post-Reveal Retrospective

- Score / Rank:
- Missed hazards:
- Lessons for future weeks:

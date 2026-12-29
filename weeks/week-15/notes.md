# week-15 (The Span): Notes

- **Week ID:** `week-15`
- **Shape:** `stream`
- **Status:** Revealed 27 Dec 2026. **Rank 1 of 16, score 96.17%** with submission #362 (23 Dec 2026, 13:02 UTC, replaces #361).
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

The brief does not settle these. Each was a guess that could cost points. None did: the [retrospective](#post-reveal-retrospective) accounts for every lost point.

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
| 3. Scale | Python 3.12: 1,000,126 synthetic dirty lines, 21.7 s, 252 MB peak, all 834,059 rows exact |
| 4. Audit | Before #361: self-review only. After #361: brief clues probed against the code, 6 defects fixed with regression tests (below). Same author, so not independent |
| 5. Regression lock | 246 tests, `weekly_check`, `weekly_run_sample` and the 1M-line run pass on #362, which is the code in `solution.py` |

The synthetic stream only holds hazards already guessed at, so its exact match says nothing about unknown ones.

### Fixed after submission #361

Resubmitted as #362. The code of both submissions is in `artifacts/my_status.json`.

- A start report with a placeholder duration of 0, resent after the end, replaced the real duration.
- Log lines with a logger name but no known message key became rows.
- Metric points with `start_time` and span ids became rows.
- Zipkin `shared: true` without a kind was INTERNAL, not SERVER.
- An HTTP status of 0 hid a usable status under the other key.
- `resource` given as a bare attribute list lost the service name.

### Found after submission #362

Not resubmitted, so `solution.py` does not have it. The fix and its test are in commit `5715ddc`.

- A `kind` such as `1E+999999` stalls the run while Python expands it to an integer. The scored data held none.

Left alone: `/orders/health` is kept as traffic, since `/products/health` could be a store page.

### Platform sanity check (read 25 Dec 2026, 06:25 UTC)

| Submission | Status | Records in | Runtime | Other |
| :--- | :--- | ---: | ---: | :--- |
| #361 | `ok` | 300 | 0.186 s | 300 rows, projected 4.4 s and 504 MB (cap 512 MB) for the full stream |
| #362 | `timeout` | 0 | 86.2 s | "runtime cap reached" |

Cause of the #362 timeout: not found. No change between #361 and #362 adds a loop, and the `kind` hang is in both. Locally, 40 synthetic runs of 300 records take at most 0.014 s on either version. The platform's own 10-line sample run finishes in about 1 s with the #362 code. A stalled sandbox fits: the scored run of the same code finished in 73.9 s with no error.

The 504 MB is the platform's projection from 300 records. The local 1M-line run peaks at 252 MB because ended spans leave through the window.

## Post-Reveal Retrospective

### Scorecard

| Metric | Value |
| :--- | :--- |
| Rank | **1 / 16** (+200 points) |
| Score and accuracy | **96.17%** (5,819,267 of 6,051,017 points) |
| Work | 2.6x median |
| Runtime | 73.9 s (cap 600 s) |
| Rows | 864,409 of 864,431, with 0 spurious and 0 duplicate |
| Hazards survived | 27 of 36 |

| Field | Correct | Wrong | Missed |
| :--- | ---: | ---: | ---: |
| `span_id` | 864,409 | 0 | 22 |
| `trace_id` | 864,391 | 0 | 40 |
| `service` | 797,824 | 66,585 | 22 |
| `kind` | 816,404 | 48,005 | 22 |
| `started_at` | 864,409 | 0 | 22 |
| `duration_ms` | 864,409 | 0 | 22 |
| `error` | 863,210 | 1,199 | 22 |

### Where the points went

A wrong cell loses 2 points against a right one, a missed cell loses 1. The 5 causes below add up to all 231,750 lost points.

| Cause | Hazard | Cells | Points lost |
| :--- | :--- | ---: | ---: |
| .NET kinds read on the protocol's scale | `native_kind` | 49,204 wrong (48,005 `kind`, 1,199 `error`) | 98,408 |
| The namespace kept in a mesh name | `mesh_names` | 36,610 wrong `service` | 73,220 |
| A dependency kept in an agent's name | `agent_service` | 27,790 wrong `service` | 55,580 |
| A pod's name kept as the service | `pod_names` | 2,185 wrong `service` | 4,370 |
| Base64 that starts with `0x` | `base64_ids` | 172 missed (22 rows, 18 more trace ids) | 172 |

### Missed hazards

Each fix was tried on a copy of the solution. It passes the 246 tests and gets the scored examples right, or a record built from the platform's description where its example is cut short. None was run on the platform.

1. **`native_kind`: .NET counts kinds from 0.** `ActivityKind` is Internal 0, Server 1, Client 2, Producer 3, Consumer 4. The protocol starts at 1. `_kind` read every number on the protocol's scale, so a served request became INTERNAL and a call became SERVER. Only 0 came out right, because unspecified also means INTERNAL. `error` depends on the side of the call, so it went wrong with it.
   - **Clue:** the same records carry a whole W3C id as `span_id` (`00-<trace>-<span>-01`). The code parsed that id and did not ask who writes ids that way.
   - **Fix:** when the span id is a whole W3C id, read a numeric kind on the .NET scale.
2. **`mesh_names`, `agent_service`, `pod_names`: a generated service name.** `tax.shop`, `ratings-postgres` and `media-w7tg8hq8t-ttspj` all look like real names, so `_service` kept them.
   - **Clue:** the name the team uses is on the same span: `istio.canonical_service`, `_dd.base_service`, `k8s.deployment.name`.
   - **Fix:** prefer the first two over `service`. Use the deployment only when `service` is that name plus a pod suffix, so `media-api` stays as it is.
3. **`base64_ids`: 1 base64 id in 2,048 starts with `0x` or `0X`.** `_id_text` took the prefix as a promise of hex and gave up when hex did not follow.
   - **Fix:** strip `0x` only when the rest is hex, and otherwise go on to base64.

The platform also marks `whole_ids`, `text_times`, `length_only`, `text_codes` and `no_response` as not handled. A hazard's score counts every cell of its records, and these share records with the causes above. Their own fields hold no wrong cell that those causes do not explain.

### What worked

- 0 wrong ids, start times or durations, in every format the stream used.
- 0 spurious and 0 duplicate rows. Probes, retries and lines that are no span added none.
- Spans logged by both sides, and spans sent while still open, merged correctly in either order.

### Lessons for future weeks

- **An odd format names its writer.** Once a record is known to come from .NET, check every field against .NET, not only the one that looked odd.
- **A wrong value that looks right needs a second source.** Before trusting a name, list the other attributes on the span that could hold it.
- **A prefix is a hint, not proof.** When a format check fails, try the next format before giving up.
- **A perfect local score proves little.** The synthetic stream held only the hazards already guessed at.

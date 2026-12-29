---
name: datadriven-weekly
description: >-
  End-to-end workflow for DataDriven Weekly challenges: fetch a brief, build and
  test a stream or batch solution, submit with weekly_submit, then run the
  post-reveal retrospective and archive the week into the catalog, README, and
  review site.
---

# DataDriven Weekly Challenge Workflow

Follow this procedure for every DataDriven Weekly challenge. All week files MUST live inside `weeks/week-XX/` (zero-padded, e.g. `weeks/week-14/`). Keep an open week off `main`, off `weeks/index.json`, and off the review site until it is revealed.

## Commit at Every Milestone

Commit to the `week-<XX>` branch as soon as each milestone below is reached, even when the work is not final. Do not wait for a push: local commits are enough, and an open week stays unpushed because the repository is public.

- Week scaffolded and brief saved (Phase 1)
- Hazard matrix and design notes written (Phase 2)
- First solution that passes the sample and local tests (Phase 3)
- Verification gate passed, and each round of audit fixes (Phase 4)
- Each submission, with its `artifacts/` and updated notes (Phase 5)
- Retrospective written (Phase 6) and week archived (Phase 7)

Before each commit, run `git status` and check that no secrets, tokens, or generated data are staged. Name the milestone in the commit message.

## Phase 1: Initialize the Week Branch & Directory

1. Check the active week and current status:
   - `weekly_list` (identify `week_id`, `shape` (`stream` or `batch`), and `freezes_at`)
   - `weekly_my_status(week_id=...)`
2. Create and switch to a dedicated Git branch from `main` before creating or editing challenge files:
   ```bash
   git checkout main && git pull --ff-only
   git checkout -b week-<XX>
   ```
3. Scaffold the week directory:
   ```bash
   uv run .agents/skills/datadriven-weekly/scripts/new_week.py <week_number> --shape <stream|batch>
   ```
4. Fetch and persist the specification into `weeks/week-XX/`:
   - Save `weekly_challenge_text(week_id=...)` -> `weeks/week-XX/challenge.md`
   - Save `weekly_challenge(week_id=...)` -> `weeks/week-XX/challenge.json`

## Phase 2: Analyze Contract & Plan for Hidden Hazards

Read `challenge.md` and `challenge.json` completely, then document findings in `weeks/week-XX/notes.md`:

- **Input contract:** Format, encoding, arrival order, retention window (for batch), dirty-data hints in the story and notes.
- **Output contract:** Exact column names, types, nullability, rounding, primary key / deduplication grain, ordering.
- **Constraints:** Runtime limit, memory limit, task or statement limits (for batch), allowed imports (for stream).
- **Hazard matrix:** List real-world failure modes implied by the domain even if they are absent from the sample:
  - Duplicates, retries, idempotency, late or out-of-order events
  - Nulls, empty strings, sentinel values, malformed syntax, truncation
  - Timezones, UTC offsets, DST transitions, midnight, week, and month rollovers
  - Schema drift, extra or missing columns, case and whitespace variance
  - Numeric precision, negative values, zero-division, floating-point drift

## Phase 3: Implement & Test Locally

- **For `stream` challenges:**
  - Write the exact submission in `weeks/week-XX/solution.py` starting from the starter contract in `challenge.json`.
  - Write `weeks/week-XX/test_solution.py` covering:
    1. Exact sample input to expected output rows from `challenge.json`
    2. Adversarial edge cases from the hazard matrix
    3. A synthetic scale test (for example 50k–200k records) for runtime and memory growth
  - Run tests via `uv run pytest weeks/week-XX`.
- **For `batch` challenges:**
  - Write the exact SQL pipeline in `weeks/week-XX/solution.sql`.
  - Build a local DuckDB harness in `weeks/week-XX/test_solution.py` to execute the multi-day or incremental schedule on the sample and adversarial synthetic days.
  - Verify idempotency, incremental state retention, and query complexity.

## Phase 4: 5-Stage Solution Verification Gate

Always read and test the exact text of `solution.py` or `solution.sql` from disk. Every stage MUST pass before calling `weekly_submit`:

1. **Stage 1 — Contract & Static Gate:**
   - Run `weekly_check(week_id=..., code=...)` and save the result to `weeks/week-XX/artifacts/check.json`. It must pass with `0` problems and `0` unaddressed `resilience` findings.
   - Run `weekly_run_sample(week_id=..., code=...)` and save the result to `weeks/week-XX/artifacts/run_sample.json`. It must match every sample cell.
2. **Stage 2 — Adversarial Hazard Suite (`test_solution.py`):**
   - Cover the sample rows plus unit tests for every clue in `challenge.md` and common blind-scoring traps: null spellings, locale and calendar edges, retries, sentinel IDs, malformed records, and spurious-row rejection.
3. **Stage 3 — Scale, Pace & Memory Gate:**
   - Run a local stress benchmark (`100k+` dirty records for `stream`; the full multi-day schedule in DuckDB for `batch`).
   - Measure wall-clock pace without `tracemalloc` overhead and peak memory separately. Confirm there are no quadratic loops or unbounded state.
4. **Stage 4 — Independent Blind Audit:**
   - Compare `challenge.md` line by line against `solution.py` or `solution.sql`, looking for crash paths, falsy or type traps, spurious rows, watermark or state bugs, and missed domain clues.
   - Add regression tests to `test_solution.py` for every finding that is fixed.
5. **Stage 5 — Regression Lock:**
   - After every optimization, refactor, or audit fix, re-run `uv run pytest weeks/week-XX`, then re-run `weekly_check` and `weekly_run_sample` before submitting.

## Phase 5: Submit & Verify Parity

Only after all 5 verification stages pass and the user approves submission:

1. Call `weekly_submit(week_id=..., code=...)` with the exact saved `solution.py` or `solution.sql`.
2. Save the response to `weeks/week-XX/artifacts/submit.json`.
3. Call `weekly_my_status(week_id=...)`, save it to `weeks/week-XX/artifacts/my_status.json`, verify the submitted code matches the solution file, and confirm `sanity_status == "ok"`, projected pace, projected memory, and the freeze deadline.

## Phase 6: Post-Reveal Retrospective

Wait until `weekly_list` shows the week as `revealed`. Do not start this phase while the week is still open.

1. Call `weekly_my_status(week_id=...)` and save the response to `weeks/week-XX/artifacts/my_status.json`.
2. Update `weeks/week-XX/notes.md` with the final score, rank, runtime, and every missed hazard or condition.

## Phase 7: Archive the Revealed Week

After the retrospective, publish the revealed week into the study archive:

1. Add or update the week in `weeks/index.json` using the same fields as the earlier archived weeks: `week_id`, `dir`, `ordinal`, `title`, `tagline`, `shape`, `platform_status`, `solved_on_platform`, `rank`, `participants`, `score`, `accuracy`, `work`, `runtime_s`, `hazard_classes`, and `files`.
2. Add or update the matching row in the README season table, including result, rank, score, work, and links to the notes, brief, and solution.
3. Build the review site locally and confirm the week appears:
   ```bash
   uv run pytest tests/test_review_site.py
   uv run python site/build.py
   ```
4. Keep the archive change on a branch and open a pull request. Do not merge an open week into `main`.

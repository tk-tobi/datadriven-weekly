---
name: datadriven-weekly
description: >-
  End-to-end workflow for DataDriven Weekly data engineering challenges via the
  datadriven-weekly MCP server. Use whenever starting a new week, fetching a
  challenge brief, building and testing a stream (Python) or batch (SQL)
  solution, submitting via weekly_submit, or running a post-reveal retrospective.
---

# DataDriven Weekly Challenge Workflow

Follow this procedure for every DataDriven Weekly challenge. All files MUST live inside `weeks/week-XX/` (zero-padded, e.g., `weeks/week-14/`).

## Phase 1: Initialize the Week Branch & Directory

1. Check the active week and current status via MCP:
   - `weekly_list` (identify `week_id`, `shape` (`stream` or `batch`), and `freezes_at`)
   - `weekly_my_status(week_id=...)`
2. Create and switch to a dedicated Git branch from `main` before creating or editing any challenge files (never develop a new week directly on `main`):
   ```bash
   git checkout main && git pull --ff-only
   git checkout -b week-<XX>
   ```
3. Scaffold the week directory before doing any work:
   ```bash
   uv run .agents/skills/datadriven-weekly/scripts/new_week.py <week_number> --shape <stream|batch>
   ```
4. Fetch and persist the full specification into `weeks/week-XX/`:
   - Save `weekly_challenge_text(week_id=...)` -> `weeks/week-XX/challenge.md`
   - Save `weekly_challenge(week_id=...)` -> `weeks/week-XX/challenge.json`

## Phase 2: Analyze Contract & Plan for Hidden Hazards

Read `challenge.md` and `challenge.json` completely, then document findings in `weeks/week-XX/notes.md`:

- **Input contract:** Format, encoding, arrival order, retention window (for batch), dirty-data hints in the story/notes.
- **Output contract:** Exact column names, types, nullability, rounding/formatting, primary key / deduplication grain, ordering.
- **Constraints:** Runtime limit, memory limit, task/statement limits (for batch), allowed imports/packages (for stream).
- **Hazard matrix:** Explicitly list real-world data failure modes implied by the domain even if absent from the sample:
  - Duplicates, retries, idempotency, late/out-of-order events
  - Nulls, empty strings, sentinel values, malformed syntax, truncation
  - Timezones, UTC offsets, DST transitions, midnight/week/month rollovers
  - Schema drift, versioned formats, extra/missing columns, case/whitespace variance
  - Numeric precision, negative values, zero-division, floating-point drift

## Phase 3: Implement & Test Locally

- **For `stream` challenges:**
  - Write the exact submission in `weeks/week-XX/solution.py` starting from the starter contract in `challenge.json`.
  - Write `weeks/week-XX/test_solution.py` covering:
    1. Exact sample input -> expected output rows from `challenge.json`,
    2. Adversarial edge cases from your hazard matrix,
    3. A synthetic scale/performance test (e.g., 50k–200k records) to check runtime and memory growth.
  - Run tests via `uv run pytest weeks/week-XX`.
- **For `batch` challenges:**
  - Write the exact SQL pipeline in `weeks/week-XX/solution.sql`.
  - Build a local DuckDB harness in `weeks/week-XX/test_solution.py` to execute the multi-day/incremental batch schedule locally on the sample and adversarial synthetic days.
  - Verify idempotency, incremental state retention (especially when raw landing tables drop old nights!), and query complexity.

## Phase 4: MCP Sandbox Validation

Always read the exact text of `solution.py` or `solution.sql` from disk (never edit inline in a tool call without saving first):

1. Run `weekly_check(week_id=..., code=...)` and save output to `weeks/week-XX/artifacts/check.json`.
2. Run `weekly_run_sample(week_id=..., code=...)` and save output to `weeks/week-XX/artifacts/run_sample.json`.
3. Verify:
   - Static checks pass with zero errors.
   - Sample run achieves 100% exact match (0 spurious, 0 duplicate, 0 missing/wrong cells).
   - **Read `resilience` warnings carefully** and fix any scale/memory/crash patterns flagged.

## Phase 5: Submit & Archive

Only after Phase 4 is clean and the user approves submission:

1. Call `weekly_submit(week_id=..., code=...)` with the exact saved `solution.py` / `solution.sql`.
2. Save the response to `weeks/week-XX/artifacts/submit.json`.
3. Confirm sanity run status (`ok`), pace, memory projection, and freeze deadline to the user.

## Phase 6: Post-Reveal Retrospective

After a week is revealed:

1. Call `weekly_my_status(week_id=...)` and save to `weeks/week-XX/artifacts/my_status.json`.
2. Update `weeks/week-XX/notes.md` with final score, rank, runtime, and every missed hazard/condition so future weeks avoid repeating the same mistakes.

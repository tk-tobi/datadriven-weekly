# Agent rules

These rules apply to agents working in this repository. The repository is a public study archive of [DataDriven Weekly](https://datadriven.dev) challenges. Solutions, notes, and scores are published only after a week is revealed.

## 1. Week branch and directory

- Create a dedicated Git branch from an up-to-date `main` before starting a new week, for example `git checkout -b week-14`. Do not develop a new challenge directly on `main`.
- Create `weeks/week-XX/` with a zero-padded week number before analyzing, coding, or submitting.
- Persist every challenge file in `weeks/week-XX/`. Do not solve, test, or submit from memory, scratch folders, or inline tool payloads alone.
- Scaffold a new week with:

```bash
uv run .agents/skills/datadriven-weekly/scripts/new_week.py <week_number> --shape <stream|batch>
```

- Required layout for every `weeks/week-XX/`:
  - `challenge.md` — brief from `weekly_challenge_text`
  - `challenge.json` — contract, sample, and expected sample rows from `weekly_challenge`
  - `solution.py` or `solution.sql` — the exact code sent to `weekly_check`, `weekly_run_sample`, and `weekly_submit`
  - `test_solution.py` — local unit, edge-case, and scale tests
  - `notes.md` — hazard hypotheses, design decisions, and the post-reveal retrospective
  - `artifacts/` — saved platform responses (`check.json`, `run_sample.json`, `submit.json`, `my_status.json`)

## 2. Challenge workflow and verification

- Follow `.agents/skills/datadriven-weekly/SKILL.md` when starting, solving, submitting, reviewing, or archiving a week.
- Fetch both `weekly_challenge_text` and `weekly_challenge` and save them before designing a solution.
- Do not call `weekly_submit` unless the user has approved submission and all five verification stages pass on the saved solution file:
  1. **Contract and static gate:** `weekly_check` passes with zero problems and zero unaddressed `resilience` findings; `weekly_run_sample` matches every sample cell.
  2. **Hazard suite:** `test_solution.py` covers the brief clues and common blind-scoring traps, including null spellings, locale and calendar edges, retries, sentinel IDs, malformed records, and spurious-row rejection.
  3. **Scale, pace, and memory:** a local benchmark stays well below the runtime and memory caps and avoids unbounded state or quadratic hot paths.
  4. **Independent review:** a fresh read of the brief against the solution looks for crash paths, falsy or type traps, spurious rows, and missed clues.
  5. **Regression lock:** re-run the local suite after every refactor, then re-run `weekly_check` and `weekly_run_sample` before submitting. After submit, confirm `weekly_my_status` shows the same code and `sanity_status: ok`.

## 3. Blind-scoring standards

Challenges are scored on hidden full-scale data with runtime and memory caps. A passing sample run is necessary and not sufficient.

- Harden solutions against nulls, missing keys, malformed records, duplicates, retries, out-of-order timestamps, timezone and DST boundaries, schema changes, whitespace or encoding quirks, late data, and zero-division cases.
- Design for scale. Avoid quadratic loops or joins, unbounded in-memory state, and repeated full-table scans where incremental or grouped work is enough.

## 4. Reveal and archive

- Keep an open week off `main`, off `weeks/index.json`, and off the review site.
- After a week is revealed, fetch `weekly_my_status`, save `weeks/week-XX/artifacts/my_status.json`, and write the score, rank, runtime, and missed hazards into `notes.md`.
- Then update `weeks/index.json` and the README season table, rebuild the review site locally, and open a pull request for the archive change.

## 5. Tooling

- Use `uv` with this repository's `pyproject.toml`. Do not install packages with a global `pip`.
- Use `uv run pytest` and DuckDB for local tests and scale checks before calling the platform sandbox.
- Never commit `setup.env` or other local secrets.

---
description: Workspace rules for solving and archiving DataDriven Weekly challenges.
---

# DataDriven Weekly — Agent Rules

This directory (`datadriven-weekly.nosync/`) is the dedicated workspace for solving DataDriven Weekly data engineering challenges via the `datadriven-weekly` MCP server. Every agent operating in this workspace MUST follow these rules.

## 1. Mandatory Per-Week Branch & Directory (No In-Memory-Only Solutions)

- **Always create a dedicated Git branch from `main` before starting a new week** (e.g., `git checkout -b week-14` from an up-to-date `main`). Never develop a new challenge directly on `main`.
- **Always create a dedicated directory under `weeks/week-XX/`** (zero-padded 2 digits, e.g., `weeks/week-14/` for `week-14`) before analyzing, coding, or submitting any challenge.
- **Never** solve, test, or submit a challenge purely in memory, scratch folders, or inline MCP tool payloads without persisting the files in `weeks/week-XX/`.
- Use the scaffold script to initialize every new week consistently:
  ```bash
  uv run .agents/skills/datadriven-weekly/scripts/new_week.py <week_number> --shape <stream|batch>
  ```
- Required layout for every `weeks/week-XX/`:
  - `challenge.md` — full brief from `weekly_challenge_text`
  - `challenge.json` — structured spec, contract, and sample from `weekly_challenge`
  - `solution.py` (for `stream` challenges) or `solution.sql` (for `batch` challenges) — the **exact** code sent to `weekly_check`, `weekly_run_sample`, and `weekly_submit`
  - `test_solution.py` — local unit, edge-case, and scale/stress tests
  - `notes.md` — hazard hypotheses, design decisions, and post-reveal retrospective
  - `artifacts/` — saved JSON responses (`check.json`, `run_sample.json`, `submit.json`, `my_status.json`)

## 2. Challenge Workflow & MCP Usage

- Load and follow the workspace skill at `.agents/skills/datadriven-weekly/SKILL.md` whenever starting, solving, submitting, or reviewing a challenge.
- Always fetch both `weekly_challenge_text` and `weekly_challenge` and save them to disk before designing a solution.
- Always run `weekly_check` and `weekly_run_sample` on the exact contents of `solution.py` / `solution.sql` and inspect the `resilience` lint feedback before submitting.
- **Submission gate:** Do NOT call `weekly_submit` unless:
  1. The exact submission file is saved on disk inside `weeks/week-XX/`,
  2. `weekly_check` passes,
  3. `weekly_run_sample` passes with 100% accuracy and all `resilience` warnings have been reviewed/addressed, and
  4. The user has asked to submit (or approved submitting).

## 3. Blind-Scoring Engineering Standards

Challenges are scored blind on hidden full-scale datasets with strict runtime and memory caps. Passing the tiny sample is necessary but **never sufficient**.

- Actively harden solutions against hidden data hazards: nulls/missing keys, malformed records, duplicates/retries, out-of-order timestamps, timezone/DST boundaries, schema evolution, whitespace/encoding quirks, late-arriving data, and boundary/zero-division cases.
- Design for scale: avoid O(N²) loops/joins, unbounded in-memory state, and full-table re-scans where incremental/streaming or indexed/grouped patterns apply.
- After a week is revealed, fetch `weekly_my_status`, save it to `weeks/week-XX/artifacts/my_status.json`, and summarize missed hazards in `weeks/week-XX/notes.md`.

## 4. Environment & Tooling

- Use **`uv`** (`uv run ...`, `uv add ...`) with this directory's `pyproject.toml`. Never run global `pip install`.
- Prefer local `uv run pytest` and `duckdb` for rapid offline testing and synthetic large-scale stress tests before hitting the MCP sandbox.
- Keep all work inside this `.nosync` workspace so macOS iCloud Drive never evicts challenge files or Git state.

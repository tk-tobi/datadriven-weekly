#!/usr/bin/env python3
"""Scaffold a standardized DataDriven Weekly challenge directory under weeks/week-XX/."""

from __future__ import annotations

import argparse
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
WEEKS_DIR = ROOT / "weeks"


NOTES_TEMPLATE = """# {week_id} — Notes

- **Week ID:** `{week_id}`
- **Shape:** `{shape}`
- **Status:** In progress

## Contract Summary
- Input:
- Output grain / PK:
- Runtime / memory limits:

## Hazard Checklist & Edge Cases
- [ ] Nulls / empty strings / malformed records
- [ ] Duplicates / retries / idempotency
- [ ] Out-of-order / late-arriving records
- [ ] Timezones / DST / boundary rollovers
- [ ] Scale / memory / O(N^2) risks

## Design Decisions


## Post-Reveal Retrospective
- Score / Rank:
- Missed hazards:
- Lessons for future weeks:
"""


def scaffold_week(week_num: int, shape: str) -> Path:
    week_id = f"week-{week_num}"
    dir_name = f"week-{week_num:02d}"
    week_dir = WEEKS_DIR / dir_name
    artifacts_dir = week_dir / "artifacts"

    week_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    notes_path = week_dir / "notes.md"
    if not notes_path.exists():
        notes_path.write_text(
            NOTES_TEMPLATE.format(week_id=week_id, shape=shape),
            encoding="utf-8",
        )

    solution_file = "solution.sql" if shape == "batch" else "solution.py"
    solution_path = week_dir / solution_file
    if not solution_path.exists():
        header = (
            f"-- {week_id} solution\n"
            if shape == "batch"
            else f'"""{week_id} solution."""\n'
        )
        solution_path.write_text(header, encoding="utf-8")

    test_path = week_dir / "test_solution.py"
    if not test_path.exists():
        test_path.write_text(
            f'"""Local tests for {week_id}."""\n',
            encoding="utf-8",
        )

    return week_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a standardized weeks/week-XX/ folder for a DataDriven Weekly challenge."
    )
    parser.add_argument(
        "week",
        help="Week number or id (e.g., 14 or week-14)",
    )
    parser.add_argument(
        "--shape",
        choices=["stream", "batch"],
        default="stream",
        help="Challenge shape: stream (Python) or batch (SQL). Default: stream.",
    )
    args = parser.parse_args()

    raw = args.week.strip().lower().removeprefix("week-")
    if not raw.isdigit():
        raise SystemExit(f"Invalid week identifier: {args.week!r} (expected e.g. 14 or week-14)")

    week_dir = scaffold_week(int(raw), args.shape)
    print(f"Scaffolded {week_dir}")


if __name__ == "__main__":
    main()

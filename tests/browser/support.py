"""What the browser tests know about the archive.

Expected values come from `weeks/`, so archiving a new week does not break them.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "site"), str(ROOT / "tests")]

import build as site  # noqa: E402

_, WEEKS = site.load_weeks()
EXERCISES = {week.dirname: site.exercise(week) for week in WEEKS}
WITH_HARDER = [name for name, task in EXERCISES.items() if task["harder"]]
WITH_DIAGRAM = [week.dirname for week in WEEKS if "```mermaid" in site.read_text(week.path / "notes.md")]


def solution(dirname: str) -> str:
    week = next(week for week in WEEKS if week.dirname == dirname)
    return site.read_text(week.solution_path())


LONGEST = max((week.dirname for week in WEEKS), key=lambda name: solution(name).count("\n"))

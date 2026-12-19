# DataDriven Weekly Workspace (`.nosync`)

Local, iCloud-excluded workspace for solving, testing, and archiving [DataDriven Weekly](https://datadriven.dev) data engineering challenges via the `datadriven-weekly` MCP server.

The `.nosync` suffix prevents macOS iCloud Drive from evicting files to `dataless` stubs so local runs, Git operations, and headless SSH sessions remain reliable.

## Season 1 — The Gauntlet

Machine-readable catalog: [`weeks/index.json`](weeks/index.json) (includes `"solved_on_platform": true | false` for GitHub Pages / static site generation).

| Week | Title | Shape | Platform Status | Rank | Score | Work | Links |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `week-01` | The Handoff | `stream` | ✅ Solved on Platform | 4 / 11 | 81.54% | 0.86x | [Notes](weeks/week-01/notes.md) · [Brief](weeks/week-01/challenge.md) · [Code](weeks/week-01/solution.py) |
| `week-02` | The Manifest | `stream` | ⬜ Not Solved on Platform | — | — | — | [Notes](weeks/week-02/notes.md) · [Brief](weeks/week-02/challenge.md) · [Starter](weeks/week-02/solution.py) |
| `week-03` | The Register | `stream` | ✅ Solved on Platform | **1 / 14** | 92.62% | 37x | [Notes](weeks/week-03/notes.md) · [Brief](weeks/week-03/challenge.md) · [Code](weeks/week-03/solution.py) |
| `week-04` | The Interface | `stream` | ⬜ Not Solved on Platform | — | — | — | [Notes](weeks/week-04/notes.md) · [Brief](weeks/week-04/challenge.md) · [Starter](weeks/week-04/solution.py) |
| `week-05` | The Close | `batch` | ⬜ Not Solved on Platform | — | — | — | [Notes](weeks/week-05/notes.md) · [Brief](weeks/week-05/challenge.md) · [Starter](weeks/week-05/solution.sql) |
| `week-06` | The Dwell | `batch` | ⬜ Not Solved on Platform | — | — | — | [Notes](weeks/week-06/notes.md) · [Brief](weeks/week-06/challenge.md) · [Starter](weeks/week-06/solution.sql) |
| `week-07` | The Timetable | `batch` | ✅ Solved on Platform | 3 / 9 | 94.46% | 1.2x | [Notes](weeks/week-07/notes.md) · [Brief](weeks/week-07/challenge.md) · [Code](weeks/week-07/solution.sql) |
| `week-08` | The Auction | `batch` | ✅ Solved on Platform | 2 / 8 | 97.03% | 16x | [Notes](weeks/week-08/notes.md) · [Brief](weeks/week-08/challenge.md) · [Code](weeks/week-08/solution.sql) |
| `week-09` | The Basket | `batch` | ⬜ Not Solved on Platform | — | — | — | [Notes](weeks/week-09/notes.md) · [Brief](weeks/week-09/challenge.md) · [Starter](weeks/week-09/solution.sql) |
| `week-10` | The Ceiling | `stream` | ⬜ Not Solved on Platform | — | — | — | [Notes](weeks/week-10/notes.md) · [Brief](weeks/week-10/challenge.md) · [Starter](weeks/week-10/solution.py) |
| `week-11` | The Switchboard | `stream` | ✅ Solved on Platform | 2 / 8 | 91.60% | 1.9x | [Notes](weeks/week-11/notes.md) · [Brief](weeks/week-11/challenge.md) · [Code](weeks/week-11/solution.py) |
| `week-12` | The Shot | `batch` | ✅ Solved on Platform | **1 / 3** | 89.05% | 1.6x | [Notes](weeks/week-12/notes.md) · [Brief](weeks/week-12/challenge.md) · [Code](weeks/week-12/solution.sql) |
| `week-13` | The Timecard | `batch` | ✅ Solved on Platform | **1 / 4** | 88.12% | 1.0x | [Notes](weeks/week-13/notes.md) · [Brief](weeks/week-13/challenge.md) · [Code](weeks/week-13/solution.sql) |

## Directory Layout

```text
datadriven-weekly.nosync/
├── AGENTS.md                         # Always-on rules for AI agents operating here
├── .agents/
│   ├── README.md                     # Overview of local agent customizations
│   └── skills/
│       └── datadriven-weekly/
│           ├── SKILL.md              # End-to-end challenge workflow & checklists
│           └── scripts/
│               └── new_week.py       # Scaffolds a new weeks/week-XX/ folder
├── weeks/
│   └── week-XX/                      # One self-contained directory per challenge
│       ├── challenge.md              # Brief from weekly_challenge_text
│       ├── challenge.json            # Full contract/sample from weekly_challenge
│       ├── solution.py | solution.sql# Exact submitted code
│       ├── test_solution.py          # Local unit & stress tests
│       ├── notes.md                  # Edge-case hypotheses & post-reveal retro
│       └── artifacts/                # Saved MCP check/sample/submit/status JSONs
├── pyproject.toml                    # uv-managed Python env (duckdb, pytest)
└── .gitignore
```

## Quick Commands

Run from inside `datadriven-weekly.nosync/`:

```bash
# Sync Python environment
uv sync

# Start a new week on its own branch from main
git checkout main && git checkout -b week-14

# Scaffold a new challenge week (e.g. week-14 stream or week-13 batch)
uv run .agents/skills/datadriven-weekly/scripts/new_week.py 14 --shape stream

# Run local tests for a specific week
uv run pytest weeks/week-14
```

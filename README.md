# DataDriven Weekly Workspace (`.nosync`)

Local, iCloud-excluded workspace for solving, testing, and archiving [DataDriven Weekly](https://datadriven.dev) data engineering challenges via the `datadriven-weekly` MCP server.

The `.nosync` suffix prevents macOS iCloud Drive from evicting files to `dataless` stubs so local runs, Git operations, and headless SSH sessions remain reliable.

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

# Scaffold a new challenge week (e.g. week-14 stream or week-13 batch)
uv run .agents/skills/datadriven-weekly/scripts/new_week.py 14 --shape stream

# Run local tests for a specific week
uv run pytest weeks/week-14
```

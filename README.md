# DataDriven Weekly

Solutions, briefs, and post-reveal notes for [DataDriven Weekly](https://datadriven.io/), a weekly data engineering challenge scored on hidden production-style data.

This repository is an independent study archive. It is not affiliated with DataDriven Weekly. Challenge briefs remain the work of the original authors; the solutions and retrospectives here are one participant's attempts.

## Review site

The archive is published at **https://tk-tobi.github.io/datadriven-weekly/**.

Each week has the brief, a page to try it yourself, the solution, scored results, and notes. Two pages help you learn from them:

- **Start here** explains how a week works, how it is scored, and the words used.
- **Patterns** files every hazard by idea instead of by week, with real records and a working fix.

The *Try it* pages run your Python or SQL in the browser and mark it by the platform's rules.

GitHub Pages deploys from `main` through [`.github/workflows/pages.yml`](.github/workflows/pages.yml). Keep the Pages source set to **GitHub Actions**.

To build the same site locally:

```bash
uv sync
uv run pytest tests/test_review_site.py
uv run python site/build.py
uv run python -m http.server --directory _site 8000
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000).

### Adding to the lessons

- **A new hazard:** add its key to the `hazards:` line of one file in `site/learn/patterns/`. Until then the Patterns page counts it as not filed yet.
- **A harder record:** add it to `site/learn/exercises.json`, and a working answer to `tests/exercise_answers.py`. The tests fail if a record cannot be solved.
- **Code in a lesson:** the tests run every sample. Python samples need an `assert`; SQL samples list their result in `-- =>` comments.

## Season 1 — The Gauntlet

Machine-readable catalog: [`weeks/index.json`](weeks/index.json).

| Week | Title | Shape | Result | Rank | Score | Work | Links |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `week-01` | The Handoff | `stream` | Solved | 4 / 11 | 81.54% | 0.86x | [Notes](weeks/week-01/notes.md) · [Brief](weeks/week-01/challenge.md) · [Code](weeks/week-01/solution.py) |
| `week-02` | The Manifest | `stream` | Practice archive | — | — | — | [Notes](weeks/week-02/notes.md) · [Brief](weeks/week-02/challenge.md) · [Starter](weeks/week-02/solution.py) |
| `week-03` | The Register | `stream` | Solved | **1 / 14** | 92.62% | 37x | [Notes](weeks/week-03/notes.md) · [Brief](weeks/week-03/challenge.md) · [Code](weeks/week-03/solution.py) |
| `week-04` | The Interface | `stream` | Practice archive | — | — | — | [Notes](weeks/week-04/notes.md) · [Brief](weeks/week-04/challenge.md) · [Starter](weeks/week-04/solution.py) |
| `week-05` | The Close | `batch` | Practice archive | — | — | — | [Notes](weeks/week-05/notes.md) · [Brief](weeks/week-05/challenge.md) · [Starter](weeks/week-05/solution.sql) |
| `week-06` | The Dwell | `batch` | Practice archive | — | — | — | [Notes](weeks/week-06/notes.md) · [Brief](weeks/week-06/challenge.md) · [Starter](weeks/week-06/solution.sql) |
| `week-07` | The Timetable | `batch` | Solved | 3 / 9 | 94.46% | 1.2x | [Notes](weeks/week-07/notes.md) · [Brief](weeks/week-07/challenge.md) · [Code](weeks/week-07/solution.sql) |
| `week-08` | The Auction | `batch` | Solved | 2 / 8 | 97.03% | 16x | [Notes](weeks/week-08/notes.md) · [Brief](weeks/week-08/challenge.md) · [Code](weeks/week-08/solution.sql) |
| `week-09` | The Basket | `batch` | Practice archive | — | — | — | [Notes](weeks/week-09/notes.md) · [Brief](weeks/week-09/challenge.md) · [Starter](weeks/week-09/solution.sql) |
| `week-10` | The Ceiling | `stream` | Practice archive | — | — | — | [Notes](weeks/week-10/notes.md) · [Brief](weeks/week-10/challenge.md) · [Starter](weeks/week-10/solution.py) |
| `week-11` | The Switchboard | `stream` | Solved | 2 / 8 | 91.60% | 1.9x | [Notes](weeks/week-11/notes.md) · [Brief](weeks/week-11/challenge.md) · [Code](weeks/week-11/solution.py) |
| `week-12` | The Shot | `batch` | Solved | **1 / 3** | 89.05% | 1.6x | [Notes](weeks/week-12/notes.md) · [Brief](weeks/week-12/challenge.md) · [Code](weeks/week-12/solution.sql) |
| `week-13` | The Timecard | `batch` | Solved | **1 / 4** | 88.12% | 1.0x | [Notes](weeks/week-13/notes.md) · [Brief](weeks/week-13/challenge.md) · [Code](weeks/week-13/solution.sql) |
| `week-14` | The Tap | `stream` | Solved | **1 / 9** | 92.39% | 3.8x | [Notes](weeks/week-14/notes.md) · [Brief](weeks/week-14/challenge.md) · [Code](weeks/week-14/solution.py) |
| `week-15` | The Span | `stream` | Solved | **1 / 16** | 96.17% | 2.6x | [Notes](weeks/week-15/notes.md) · [Brief](weeks/week-15/challenge.md) · [Code](weeks/week-15/solution.py) |

Stream weeks are Python handlers. Batch weeks are SQL DAGs. Weeks marked **Practice archive** were revealed on the platform but not submitted there; the files are kept for later study.

## Repository layout

```text
.
├── weeks/
│   └── week-XX/
│       ├── challenge.md       # Challenge brief
│       ├── challenge.json     # Contract, sample, and expected sample rows
│       ├── solution.py|.sql   # Submitted solution, or starter for practice weeks
│       ├── test_solution.py   # Local tests
│       ├── notes.md           # Design notes and post-reveal retrospective
│       └── artifacts/         # Saved platform status after reveal
├── site/                      # Review-site generator
│   ├── learn/                 # Start page, pattern lessons, exercises
│   └── static/                # Styles, scripts and the in-browser runner
├── tests/                     # Generator tests
│   └── browser/               # Checks of the built site in a real browser
├── AGENTS.md                  # Agent rules for solving and archiving weeks
├── .agents/                   # Challenge workflow and week scaffold
└── .github/workflows/         # Pages deploy and pull-request checks
```

## Local development

```bash
uv sync
uv run pytest weeks/week-13
uv run pytest tests/test_review_site.py
```

The browser tests open the built site in a real browser: filters, themes, diagrams, running code on **Try it**, sideways scrolling on phones, and accessibility. They need the internet and take about a minute.

```bash
uv sync --group browser
uv run --group browser playwright install chromium   # once
uv run --group browser pytest tests/browser -n 4
```

Add `--browser firefox` after installing it the same way. Every pull request runs both. `--browser webkit` (Safari's engine) also works but is not part of the checks, because it is slow to install and can be unstable.

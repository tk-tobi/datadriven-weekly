"""The "Try it" pages, running real code. Python and DuckDB come from jsDelivr."""

import re

import pytest

pytest.importorskip("pytest_playwright", reason="needs `uv sync --group browser`")

from exercise_answers import ANSWERS  # noqa: E402
from playwright.sync_api import expect  # noqa: E402
from support import EXERCISES, WITH_HARDER, solution, site  # noqa: E402

LOAD_AND_RUN = 60_000  # ms: a download of several MB, then up to 15 s of running
EMPTY = "class Handler:\n    def process(self, raw): return []\n    def finalize(self): return []\n"
BATCH = "week-13"


def run(page, code=None, button="#run"):
    """Run the code and wait until the page is ready for another run."""
    if code is not None:  # not fill(): WebKit needs over 15 s to insert the longest solution that way
        page.locator("#code").evaluate("(box, code) => { box.value = code; box.dispatchEvent(new Event('input')); }", code)
    page.click(button)
    expect(page.locator(button)).to_be_enabled(timeout=LOAD_AND_RUN)


# --- Python weeks ----------------------------------------------------------


# The week 1 solution returns 0.0 where its sample wants "0.00", so it misses two cells.
@pytest.mark.parametrize("week", [week for week in WITH_HARDER if week != "week-01"])
def test_archived_solution_passes_the_sample_and_fails_the_harder_records(page, week):
    page.goto(f"weeks/{week}/try.html")
    run(page, solution(week))
    expect(page.locator("#output .lead")).to_contain_text("Every cell matches")
    expect(page.locator("#next")).to_be_visible()
    run(page, button="#run-harder")
    expect(page.locator("#harder-output .lead")).to_contain_text(f"0 of {len(EXERCISES[week]['harder'])} solved")


@pytest.mark.parametrize("week", WITH_HARDER)
def test_reference_answer_solves_every_harder_record(page, week):
    page.goto(f"weeks/{week}/try.html")
    run(page, ANSWERS[week], button="#run-harder")
    expect(page.locator("#harder-output .lead")).to_contain_text("That is every one")


def test_starter_scores_but_does_not_pass(page):
    page.goto("weeks/week-01/try.html")
    run(page)
    task = EXERCISES["week-01"]
    possible = len(task["expected"]) * len(task["columns"])
    expect(page.locator("#output .lead")).to_contain_text(f"of {possible} points")
    expect(page.locator("#next")).to_be_hidden()


def test_errors_name_the_line_and_keep_what_was_printed(page):
    page.goto("weeks/week-01/try.html")
    run(page, "class Handler:\n    def process(self, raw):\n        print('seen')\n        return raw.nope\n    def finalize(self):\n        return []\n")
    expect(page.locator("#output .problem")).to_contain_text(re.compile(r"Line 4: AttributeError.*\(on record 1\)"))
    expect(page.locator("#output .printed")).to_contain_text("seen")
    run(page, "class Handler\n    pass\n")
    expect(page.locator("#output .problem")).to_contain_text("Line 1: SyntaxError")


def test_endless_loop_is_stopped_and_the_next_run_works(page):
    page.goto("weeks/week-01/try.html")
    run(page, "while True:\n    pass\n")
    expect(page.locator("#status")).to_contain_text("Stopped after 15 seconds")
    run(page, EMPTY)
    expect(page.locator("#output .lead")).to_contain_text("0 of ")
    expect(page.locator("#status")).to_be_empty()


def test_time_zones_are_available(page):
    page.goto("weeks/week-03/try.html")
    zone = 'from zoneinfo import ZoneInfo\nfrom datetime import datetime\nprint(datetime(2026, 7, 1, tzinfo=ZoneInfo("America/Chicago")).isoformat())\n'
    run(page, zone + EMPTY)
    expect(page.locator("#output .printed")).to_contain_text("-05:00")


# --- SQL weeks -------------------------------------------------------------


def test_sql_starter_runs_and_errors_are_explained(page):
    page.goto(f"weeks/{BATCH}/try.html")
    run(page)
    expect(page.locator("#output .lead")).to_contain_text(re.compile(r"of \d+ points"))
    run(page, "SELECT nope FROM punches")
    expect(page.locator("#output .problem")).to_contain_text("nope")


def test_sql_expected_rows_score_full_marks_and_types_are_strict(page):
    task = EXERCISES[BATCH]
    names = [column["name"] for column in task["columns"]]

    def query(literal):
        rows = ", ".join("(" + ", ".join(literal(row[name]) for name in names) + ")" for row in task["expected"])
        return f"SELECT * FROM (VALUES {rows}) AS t({', '.join(names)});"

    page.goto(f"weeks/{BATCH}/try.html")
    run(page, query(lambda value: str(value) if isinstance(value, int) else site.sql_literal(value)))
    expect(page.locator("#output .lead")).to_contain_text("Every cell matches")
    expect(page.locator("#next")).to_be_visible()

    integers = sum(isinstance(row[name], int) for row in task["expected"] for name in names)
    run(page, query(site.sql_literal))  # the same rows with every number quoted as text
    expect(page.locator("#output .lead")).to_contain_text(f"{integers} wrong")
    expect(page.locator("#next")).to_be_hidden()


# --- The page around the code ----------------------------------------------


def test_nothing_heavy_loads_until_run(page):
    requested = []
    page.on("request", lambda request: requested.append(request.url))
    page.goto("weeks/week-01/try.html", wait_until="networkidle")
    assert [url for url in requested if re.search("pyodide|duckdb", url)] == []


def test_work_is_kept_and_progress_shows_elsewhere(page):
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto("weeks/week-03/try.html")
    page.fill("#guess-text", "times without a zone")
    run(page, solution("week-03"))
    page.reload()
    expect(page.locator("#code")).to_have_value(solution("week-03"))
    expect(page.locator("#guess-text")).to_have_value("times without a zone")

    page.goto("weeks/week-03/")
    expect(page.locator(".path .done")).to_have_count(2)
    page.goto("index.html")
    expect(page.locator("[data-week=week-03] .you")).to_have_text(re.compile(r"You: (\d+) of \1 on the sample"))

    page.goto("weeks/week-03/try.html")
    page.click("#reset")
    expect(page.locator("#code")).to_have_value(EXERCISES["week-03"]["starter"])


def test_tab_indents_and_escape_then_tab_leaves(page):
    page.goto("weeks/week-01/try.html")
    page.fill("#code", "")
    page.focus("#code")
    page.keyboard.type("def f():")
    page.keyboard.press("Enter")
    page.keyboard.type("x")
    page.keyboard.press("Tab")
    expect(page.locator("#code")).to_have_value("def f():\n    x    ")
    page.keyboard.press("Escape")
    page.keyboard.press("Tab")
    expect(page.locator("#code")).not_to_be_focused()

"""Finding a week and reading it: filters, links, listings, themes, diagrams."""

import re

import pytest

pytest.importorskip("pytest_playwright", reason="needs `uv sync --group browser`")

from playwright.sync_api import expect  # noqa: E402
from support import LONGEST, WEEKS, WITH_DIAGRAM, solution  # noqa: E402

LIGHT, DARK = "rgb(251, 252, 248)", "rgb(15, 20, 18)"


def shown(page, selector):
    return page.locator(selector).filter(visible=True)


# --- Filters and links -----------------------------------------------------


@pytest.mark.parametrize(
    ("address", "items"),
    [
        ("index.html", "#season > li"),
        ("lessons.html", "#lessons tbody tr"),
        ("weeks/week-13/results.html", "#hazards tbody tr"),
    ],
)
def test_filters_show_what_they_count(page, address, items):
    page.goto(address)
    buttons = page.locator("[data-show]").all()
    assert len(buttons) > 1
    for button in buttons:
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(shown(page, items)).to_have_count(int(button.locator("span").inner_text()))


def test_search_narrows_empties_and_clears(page):
    page.goto("index.html")
    weeks = shown(page, "#season > li")
    page.fill("#season-search", WEEKS[-1].title)
    expect(weeks).to_have_count(1)
    page.fill("#season-search", "zzz")
    expect(weeks).to_have_count(0)
    expect(page.locator("#season-empty")).to_be_visible()
    page.click("#season-empty [data-clear]")
    expect(weeks).to_have_count(len(WEEKS))
    expect(page.locator("#season-empty")).to_be_hidden()


def test_filter_survives_back(page):
    page.goto("index.html")
    page.click("[data-show=batch]")
    page.fill("#season-search", "time")
    count = shown(page, "#season > li").count()
    assert 0 < count < len(WEEKS)
    shown(page, "#season > li h2 a").first.click()
    page.wait_for_url("**/weeks/**")
    page.go_back()
    expect(page.locator("[data-show=batch]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#season-search")).to_have_value("time")
    expect(shown(page, "#season > li")).to_have_count(count)


def test_slash_focuses_search(page):
    page.goto("index.html")
    page.keyboard.press("/")
    expect(page.locator("#season-search")).to_be_focused()
    expect(page.locator("#season-search")).to_have_value("")


def test_season_row_opens_the_week_and_its_bars_open_the_results(page):
    page.goto("index.html")
    row = page.locator("[data-week=week-01]")
    row.locator(".story p").first.click(force=True)  # the title's link covers the whole row
    page.wait_for_url("**/week-01/")
    page.go_back()
    row.locator(".strip").click(position={"x": 40, "y": 60})
    page.wait_for_url("**/week-01/results.html")


def test_hazard_bar_explains_itself(page):
    page.goto("index.html")
    page.locator(".strip i.missed").first.hover()
    expect(page.locator(".tip")).to_contain_text(re.compile("survived, got through"))


def test_lessons_sort_and_link_to_their_hazard(page):
    page.goto("lessons.html")
    rows = page.locator("#lessons tbody tr")
    values = "(rows, name) => rows.map((row) => Number(row.dataset[name]))"
    survived = rows.evaluate_all(values, "survived")
    assert survived == sorted(survived)
    link = rows.first.locator("a").first
    page.select_option("[data-sort]", "records")
    records = rows.evaluate_all(values, "records")
    assert records == sorted(records, reverse=True)

    fragment = link.get_attribute("href").split("#")[1]
    link.click()
    page.wait_for_url(f"**/results.html#{fragment}")
    expect(page.locator(f"#{fragment}")).to_be_in_viewport()


def test_bar_link_brings_back_a_filtered_row(page):
    page.goto("weeks/week-13/results.html")
    page.click("[data-show=missed]")
    bar = page.locator(".bars a.handled").first
    row = page.locator(bar.get_attribute("href"))
    expect(row).to_be_hidden()
    bar.click()
    expect(row).to_be_in_viewport()


def test_changing_week_keeps_the_tab(page):
    page.goto("weeks/week-13/results.html")
    page.click('.rail a[aria-label^="Week 12"]')
    page.wait_for_url("**/week-12/results.html")


def test_answers_stay_folded_until_asked_for(page):
    page.goto("weeks/week-13/index.html")
    answer = page.get_by_role("heading", name="What got through")
    expect(answer).to_be_hidden()
    page.click(".spoiler summary")
    expect(answer).to_be_visible()


# --- Theme -----------------------------------------------------------------


def test_light_is_the_default_and_dark_is_remembered(page):
    page.emulate_media(color_scheme="dark")  # the system preference does not decide
    page.goto("index.html")
    body, toggle = page.locator("body"), page.locator("#theme-toggle")
    expect(body).to_have_css("background-color", LIGHT)
    expect(toggle).to_have_attribute("aria-label", "Switch to dark theme")
    toggle.click()
    expect(body).to_have_css("background-color", DARK)
    page.reload()
    expect(body).to_have_css("background-color", DARK)
    expect(toggle).to_have_attribute("aria-label", "Switch to light theme")
    toggle.click()
    page.reload()
    expect(body).to_have_css("background-color", LIGHT)


# --- Solution listing ------------------------------------------------------


@pytest.mark.parametrize("font", ["the site's", "Courier New"])
def test_bands_and_numbers_stay_level_with_the_code(page, font):
    """Bands repeat by line height, so one taller line moves every band after it."""
    page.goto(f"weeks/{LONGEST}/solution.html")
    if font != "the site's":  # coloured words in another font, as when a web font is missing or late
        page.add_style_tag(content=f".line span {{ font-family: '{font}', 'Liberation Mono' !important; }}")
    lines = page.locator("#source .line")
    expect(lines).to_have_count(len(solution(LONGEST).rstrip("\n").split("\n")))
    heights = lines.evaluate_all("(lines) => lines.map((line) => line.getBoundingClientRect().height)")
    assert set(heights) == {page.locator("#source").evaluate("(e) => parseFloat(getComputedStyle(e).lineHeight)")}


def test_copy_gives_the_exact_source(page):
    # Reading the real clipboard needs a permission only Chromium has.
    page.add_init_script("navigator.clipboard.writeText = async (text) => { window.copied = text; }")
    page.goto(f"weeks/{LONGEST}/solution.html")
    page.click("#copy-source")
    expect(page.locator("#copy-source")).to_have_text("Copied")
    assert page.evaluate("copied").rstrip() == solution(LONGEST).rstrip()


def test_line_links_mark_their_range(page):
    page.goto("weeks/week-01/solution.html?to=50#L-47")
    marked = page.locator(".marked")
    expect(marked).to_have_count(4)
    expect(marked.first).to_have_id("L-47")
    expect(marked.first).to_be_in_viewport()


def test_clicking_line_numbers_builds_a_link(page):
    page.goto("weeks/week-01/solution.html")
    page.click("#L-5", position={"x": 60, "y": 8})
    page.click("#L-8", position={"x": 60, "y": 8}, modifiers=["Shift"])
    expect(page.locator(".marked")).to_have_count(4)
    expect(page).to_have_url(re.compile(r"\?to=8#L-5$"))


def test_line_wrap_is_remembered(page):
    page.goto(f"weeks/{LONGEST}/solution.html")
    fits = "() => { const s = document.querySelector('#source'); return s.scrollWidth <= s.clientWidth; }"
    assert not page.evaluate(fits)
    page.click("#wrap-toggle")
    expect(page.locator("#wrap-toggle")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate(fits)
    page.reload()
    expect(page.locator("#wrap-toggle")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate(fits)


def test_outline_jumps_to_the_line(page):
    page.goto("weeks/week-11/solution.html")
    page.click(".outline summary")
    link = page.locator(".outline li a").last
    line = page.locator(link.get_attribute("href"))
    link.click()
    expect(line).to_have_class(re.compile("marked"))
    expect(line).to_be_in_viewport()


# --- Diagrams --------------------------------------------------------------


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("week", WITH_DIAGRAM)
def test_diagrams_draw_legibly_in_both_themes(page, week, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"weeks/{week}/notes.html")
    drawn = page.locator(".mermaid:not(.loading) svg")
    expect(drawn).to_have_count(page.locator(".mermaid").count())
    before = drawn.first.inner_html()
    page.click("#theme-toggle")
    page.wait_for_function("(old) => document.querySelector('.mermaid svg')?.innerHTML !== old", arg=before)
    expect(drawn).to_have_count(page.locator(".mermaid").count())
    assert "Syntax error" not in page.locator("main").inner_text()
    label_px = drawn.evaluate_all("(all) => all.map((s) => 15 * s.getBoundingClientRect().width / s.viewBox.baseVal.width)")
    assert min(label_px) >= 12
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

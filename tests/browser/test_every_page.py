"""Layout and accessibility across the whole site."""

import pytest

pytest.importorskip("pytest_playwright", reason="needs `uv sync --group browser`")

AXE = "https://cdn.jsdelivr.net/npm/axe-core@4.14.1/axe.min.js"
AXE_RULES = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa", "best-practice"]

# One of each kind of page, plus the ones with unusual content.
KINDS = [
    "index.html",
    "start.html",
    "patterns.html",
    "patterns/ids.html",
    "lessons.html",
    "weeks/week-01/index.html",
    "weeks/week-13/index.html",
    "weeks/week-13/brief.html",
    "weeks/week-01/try.html",
    "weeks/week-13/try.html",
    "weeks/week-11/solution.html",
    "weeks/week-13/results.html",
    "weeks/week-05/results.html",  # practice week, nothing scored
    "weeks/week-13/notes.html",
]

# How wide the page got, and the elements past its right edge that no scrolling box contains.
OVERFLOWING = """() => {
  if (document.documentElement.scrollWidth <= innerWidth) return null;
  const escapes = (e) => {
    if (e.getBoundingClientRect().right <= innerWidth + 1) return false;
    for (let up = e.parentElement; up && up !== document.body; up = up.parentElement)
      if (getComputedStyle(up).overflowX !== "visible") return false;
    return true;
  };
  const names = [...document.querySelectorAll("body *")].filter(escapes).slice(0, 3)
    .map((e) => `${e.tagName}.${e.className} ${e.textContent.trim().slice(0, 40)}`);
  return [`${document.documentElement.scrollWidth}px wide`, ...names];
}"""


@pytest.fixture(scope="session")
def addresses(base_url, tmp_path_factory):
    root = next(tmp_path_factory.getbasetemp().glob("served*")) / "datadriven-weekly"
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*.html") if path.name != "404.html")


@pytest.mark.parametrize("width", [360, 820])
def test_no_page_scrolls_sideways(page, addresses, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.route("**/mermaid*", lambda route: route.abort())  # diagrams have their own test
    wide = {}
    for address in addresses:
        page.goto(address, wait_until="domcontentloaded")
        if (found := page.evaluate(OVERFLOWING)) is not None:
            wide[address] = found
    assert len(addresses) > 100
    assert wide == {}


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("address", KINDS)
def test_page_is_accessible(page, address, theme):
    page.add_init_script(f"localStorage.setItem('ddw-theme', '{theme}')")
    page.goto(address)
    page.evaluate("document.fonts.ready.then(() => null)")
    page.wait_for_function("[...document.querySelectorAll('.mermaid')].every((e) => e.querySelector('svg'))")
    page.add_script_tag(url=AXE)
    violations = page.evaluate("(rules) => axe.run(document, { runOnly: rules }).then((r) => r.violations)", AXE_RULES)
    assert [(v["id"], v["help"], v["nodes"][0]["html"][:160]) for v in violations] == []

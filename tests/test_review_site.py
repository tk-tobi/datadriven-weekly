from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pytest

BUILD_PATH = Path(__file__).resolve().parents[1] / "site" / "build.py"
SPEC = importlib.util.spec_from_file_location("review_site_build", BUILD_PATH)
site = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["review_site_build"] = site
SPEC.loader.exec_module(site)


class Page(HTMLParser):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ids: list[str] = []
        self.headings = 0
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        self.headings += tag == "h1"


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    return site.build(tmp_path_factory.mktemp("review") / "site")


@pytest.fixture(scope="module")
def pages(out: Path) -> dict[Path, Page]:
    return {path.resolve(): Page(path.read_text(encoding="utf-8")) for path in out.rglob("*.html")}


def read(out: Path, name: str) -> str:
    return (out / name).read_text(encoding="utf-8")


# --- Archive ---------------------------------------------------------------


def test_slug_week_id():
    assert site.slug_week_id("week-1") == "week-01"
    assert site.slug_week_id("week-13") == "week-13"


def test_load_weeks_includes_archived_season():
    catalog, weeks = site.load_weeks()
    assert catalog["season_title"] == "The Gauntlet"
    assert [week.dirname for week in weeks][:3] == ["week-01", "week-02", "week-03"]
    assert any(week.dirname == "week-13" and week.solved for week in weeks)


def test_build_writes_every_page(out: Path):
    _, weeks = site.load_weeks()
    for week in weeks:
        for name in ("index", "brief", "notes", "solution", "results"):
            assert week.title in read(out, f"weeks/{week.dirname}/{name}.html")
    for name in ("assets/style.css", "assets/app.js", "assets/favicon.svg", ".nojekyll", "404.html"):
        assert (out / name).exists()
    manifest = json.loads(read(out, "manifest.json"))
    assert len(manifest["weeks"]) == len(weeks)


# --- Whole-site checks -----------------------------------------------------


def test_internal_links_and_anchors_resolve(out: Path, pages: dict[Path, Page]):
    broken = []
    for path, page in pages.items():
        if path.name == "404.html":  # links from the deployed root
            continue
        for href in page.links:
            if re.match(r"https?:", href):
                continue
            address, _, fragment = href.partition("#")
            address = address.split("?")[0]
            target = (path.parent / address).resolve() if address else path
            if target.is_dir():
                target /= "index.html"
            if target not in pages or (fragment and fragment not in pages[target].ids):
                broken.append(f"{path.relative_to(out.resolve())} -> {href}")
    assert not broken


def test_pages_have_one_title_and_unique_ids(pages: dict[Path, Page]):
    for path, page in pages.items():
        assert page.headings == 1, path
        assert [i for i, n in Counter(page.ids).items() if n > 1] == [], path


def test_no_local_paths_are_published(out: Path):
    for path in out.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert "file://" not in text, path
        assert "/Users/" not in text, path


def test_every_page_links_to_the_platform(pages: dict[Path, Page]):
    for path, page in pages.items():
        assert "https://datadriven.io/" in page.links, path


def test_diagram_library_loads_only_where_needed(out: Path):
    for path in out.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert ('class="mermaid"' in text) == (site.MERMAID_SRC in text), path
    assert 'class="mermaid"' in read(out, "weeks/week-13/notes.html")


def test_404_uses_the_deployed_base_path(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SITE_BASE_PATH", "/datadriven-weekly")
    page = read(site.build(tmp_path / "site"), "404.html")
    assert 'href="/datadriven-weekly/assets/style.css"' in page
    assert 'href="/datadriven-weekly/weeks/week-13/"' in page


def test_light_is_the_default_theme(out: Path):
    css, script = read(out, "assets/style.css"), read(out, "assets/app.js")
    assert re.search(r":root \{\s*color-scheme: light;", css)
    assert "prefers-color-scheme" not in css + script
    assert "data-theme=" not in read(out, "index.html").split("<body>")[0]


# --- Filters ---------------------------------------------------------------


def test_hidden_attribute_beats_component_display(out: Path):
    """Filters hide items with [hidden]; a component's display must not undo it."""
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important", read(out, "assets/style.css"))


@pytest.mark.parametrize(
    ("page", "target"),
    [("index.html", "season"), ("lessons.html", "lessons"), ("weeks/week-13/results.html", "hazards")],
)
def test_filter_counts_match_their_items(out: Path, page: str, target: str):
    text = read(out, page)
    items = [tags.split() for tags in re.findall(r'data-tags="([^"]*)"', text)]
    options = re.findall(r'data-show="(\w+)"[^>]*>[^<]*<span>(\d+)</span>', text)
    assert f'data-filter-for="{target}"' in text
    assert f'id="{target}-empty"' in text
    for key, count in options:
        assert int(count) == (len(items) if key == "all" else sum(key in tags for tags in items)), key


# --- Hazards and scores ----------------------------------------------------


def test_hazard_without_scored_records_did_not_get_through():
    assert site.hazard_state({"handled": True, "records": 5}) == "handled"
    assert site.hazard_state({"handled": False, "records": 5}) == "missed"
    assert site.hazard_state({"handled": False, "records": 0, "survived_pct": 100.0}) == "unscored"


def test_survival_is_always_a_percentage():
    """0.9 means 0.9%, not 90%."""
    assert site.survived({"handled": False, "records": 5, "survived_pct": 0.9}) == 0.9
    assert "0.9%" in site.meter(0.9, "missed")


def test_lessons_are_ordered_worst_first_and_agree_with_results(out: Path):
    lessons = read(out, "lessons.html")
    shares = [float(value) for value in re.findall(r'data-survived="([\d.]+)"', lessons)]
    assert shares and shares == sorted(shares)
    _, weeks = site.load_weeks()
    missed = 0
    for week in weeks:
        results = read(out, f"weeks/{week.dirname}/results.html")
        missed += len(re.findall(r'data-tags="missed"', results))
    assert missed == len(shares)


def test_score_breakdown_adds_up_for_every_scored_week(out: Path):
    _, weeks = site.load_weeks()
    for week in weeks:
        if week.result:
            assert "in row penalties" in read(out, f"weeks/{week.dirname}/results.html"), week.dirname


# --- Markdown --------------------------------------------------------------


def test_archive_links_point_at_site_pages():
    local = "file:///Users/someone/repo/weeks/week-01/"
    assert site.archive_href(local + "solution.py#L47-L50", "week-01") == "solution.html?to=50#L-47"
    assert site.archive_href(local + "solution.py#L7", "week-01") == "solution.html#L-7"
    assert site.archive_href(local + "solution.py", "week-02") == "../week-01/solution.html"
    assert site.archive_href("./solution.sql", "week-13") == "solution.html"
    assert site.archive_href("challenge.md") == "brief.html"
    assert site.archive_href("https://example.com/notes.md") == "https://example.com/notes.md"
    assert site.archive_href("file:///Users/someone/secret.txt") is None


def test_markdown_follows_github_rules():
    page = site.render_markdown("Because:\n1. one\n  - nested\n2. two\n\n$\\text{a\\_b} = 1$ and $5 or $10")
    assert "<ol>" in page.html and "<ul>" in page.html
    assert "<math" in page.html and "a_b" in page.html
    assert "$5 or $10" in page.html


def test_brief_keeps_its_plain_text_layout():
    brief = (
        "## Schema\nExactly these keys.\n"
        "  call_id        text, KEY, not null   The id.\n"
        "  caller         text, nullable   E.164.\n"
        "- A note.\n"
        '{"call_id": "a", "caller": null}\n{"call_id": "b", "caller": null}\n'
        "class Handler:\n    def process(self): ...\n"
    )
    page = site.render_markdown(site.brief_to_markdown(brief), raw_html=False, math=False).html
    assert page.count("<tr>") == 2
    assert "<li>A note.</li>" in page
    assert page.count('<div class="codeblock">') == 2
    assert "<p>class Handler:" not in page


def test_takeaways_are_found_under_any_section_number():
    notes = "## 7. Key Takeaways\n1. Keep this.\n\n## 8. Appendix\nNot this."
    assert site.takeaways_markdown(notes) == "1. Keep this."


# --- Code ------------------------------------------------------------------


def test_listing_has_one_numbered_span_per_source_line(out: Path):
    source = (site.WEEKS_DIR / "week-13" / "solution.sql").read_text(encoding="utf-8")
    page = read(out, "weeks/week-13/solution.html")
    listing = page[page.index('id="source"') : page.index("</pre>")]
    assert len(re.findall(r'class="line" id="L-\d+"', listing)) == len(source.rstrip().splitlines())
    code = site.html.unescape(re.sub(r"<[^>]+>", "", listing[listing.index("<code>") :]))
    assert code.rstrip() == source.rstrip()

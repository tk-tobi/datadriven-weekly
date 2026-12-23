#!/usr/bin/env python3
"""Build the DataDriven Weekly review site from the weeks/ archive."""

from __future__ import annotations

import ast
import html
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from latex2mathml.converter import convert as latex_to_mathml
from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.dollarmath import dollarmath_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

ROOT = Path(__file__).resolve().parents[1]
WEEKS_DIR = ROOT / "weeks"
INDEX_PATH = WEEKS_DIR / "index.json"
STATIC_DIR = Path(__file__).resolve().parent / "static"
LEARN_DIR = Path(__file__).resolve().parent / "learn"
DEFAULT_OUT = ROOT / "_site"

REPO_URL = "https://github.com/tk-tobi/datadriven-weekly"
PLATFORM_URL = "https://datadriven.io/"

# Loaded only on pages that contain a diagram.
MERMAID_SRC = "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js"
MERMAID_SRI = "sha384-rbtjAdnIQE/aQJGEgXrVUlMibdfTSa4PQju4HDhN3sR2PmaKFzhEafuePsl9H/9I"

FONTS_URL = (
    "https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800"
    "&family=IBM+Plex+Mono:ital,wght@0,400;0,600;1,400&display=swap"
)

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="10" fill="#fbfcf8"/>'
    '<path d="M0 12h64v13H0zM0 38h64v13H0z" fill="#bfe0c4"/>'
    '<path d="M16 50V20h8v30zM28 50V14h8v36z" fill="#14201a"/>'
    '<path d="M40 50V34h8v16z" fill="#d4281a"/>'
    "</svg>"
)


# ---------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def slug_week_id(week_id: str) -> str:
    match = re.fullmatch(r"week-(\d+)", week_id.strip())
    if not match:
        raise ValueError(f"Unsupported week id: {week_id}")
    return f"week-{int(match.group(1)):02d}"


def week_id_from_dir(dirname: str) -> str:
    match = re.fullmatch(r"week-(\d+)", dirname)
    if not match:
        raise ValueError(f"Unsupported week directory: {dirname}")
    return f"week-{int(match.group(1))}"


def pct(value: float | None) -> str:
    """Format a 0..1 share as a percentage."""
    return "—" if value is None else f"{value * 100:.2f}%"


def pct100(value: float | None) -> str:
    """Format a 0..100 share as a percentage."""
    return "—" if value is None else f"{value:.1f}%"


def num(value: Any) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.1f}"
    return str(value)


def ordinal(value: int) -> str:
    if value % 100 in (11, 12, 13):
        return f"{value}th"
    return f"{value}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(value % 10, 'th') }"


def plural(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def timestamp(value: Any) -> str:
    """Render an ISO timestamp as readable UTC, falling back to the raw text."""
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return esc(value)
    label = f"{parsed.day} {parsed:%b %Y, %H:%M} UTC"
    return f'<time datetime="{esc(value)}">{label}</time>'


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Code and Markdown
# ---------------------------------------------------------------------------


def highlight_code(code: str, language: str = "", *, line_ids: bool = False) -> str:
    """Highlight code, optionally wrapping each line in <span id="L-n">.

    CSS numbers those spans, so a number cannot drift from its line and is never
    part of a copied selection.
    """
    try:
        lexer = get_lexer_by_name(language or "text", stripnl=False)
    except ClassNotFound:
        lexer = get_lexer_by_name("text", stripnl=False)
    rendered = highlight(code.rstrip() + "\n", lexer, HtmlFormatter(nowrap=True))
    if not line_ids:
        return rendered
    # Pygments closes and reopens token spans at every newline, so splitting is safe.
    return "".join(
        f'<span class="line" id="L-{n}">{line}\n</span>'
        for n, line in enumerate(rendered.rstrip("\n").split("\n"), start=1)
    )


def code_block(code: str, language: str = "") -> str:
    return (
        '<div class="codeblock"><pre tabindex="0"><code>'
        f"{highlight_code(code, language)}</code></pre></div>"
    )


def diagram_block(source: str) -> str:
    return (
        '<figure class="diagram"><div class="scroll" tabindex="0">'
        f'<pre class="mermaid">{esc(source.strip())}</pre></div></figure>'
    )


SCHEMA_LINE = re.compile(r"^\s*(\S+)\s{2,}(\S.*?)\s{3,}(\S.*)$")


def schema_block(source: str) -> str:
    """Render the brief's aligned `name   type   meaning` lines as a table."""
    rows = "".join(
        f'<tr><td data-l="Name"><code>{esc(m[1])}</code></td><td data-l="Type">{esc(m[2])}</td>'
        f'<td data-l="Meaning"><span>{esc(m[3])}</span></td></tr>'
        for m in map(SCHEMA_LINE.match, source.strip("\n").splitlines())
        if m
    )
    return f'<div class="scroll"><table class="data schema stack"><tbody>{rows}</tbody></table></div>'


def math_block(source: str, *, display: bool) -> str:
    try:
        formula = latex_to_mathml(source.replace(r"\_", "_"), display="block" if display else "inline")
    except Exception:  # noqa: BLE001 - a bad formula should not stop the build
        return f"<code>{esc(source)}</code>"
    # Firefox does not scroll <math> itself. A span, because this can sit inside a paragraph.
    return f'<span class="formula" tabindex="0">{formula}</span>' if display else formula


ARCHIVE_LINK = re.compile(
    r"^(?:(?:file://.*/|(?:\.\./)*|\./)(?:weeks/)?(week-\d+)/|file://.*/|(?:\.\./)+|\./)?"
    r"(solution\.(?:py|sql)|notes\.md|challenge\.md)(?:#L(\d+)(?:-L?(\d+))?|#(\S+))?$"
)
ARCHIVE_PAGES = {"notes.md": "notes.html", "challenge.md": "brief.html"}


def archive_href(href: str, dirname: str = "") -> str | None:
    """Map a link between archived files to its page on the site.

    Returns None for local file links that have no page, so a path on the
    author's machine is never published.
    """
    match = ARCHIVE_LINK.match(href)
    if not match:
        return None if href.startswith("file:") else href
    week, filename, first, last, fragment = match.groups()
    target = ARCHIVE_PAGES.get(filename, "solution.html")
    if week and week != dirname:
        target = f"../{week}/{target}"
    if first:
        return f"{target}{f'?to={last}' if last else ''}#L-{first}"
    return f"{target}#{fragment}" if fragment else target


@dataclass
class Document:
    html: str
    toc: list[tuple[int, str, str]] = field(default_factory=list)

    @property
    def has_diagram(self) -> bool:
        return 'class="mermaid"' in self.html


def _render_fence(self: Any, tokens: list[Token], idx: int, options: Any, env: Any) -> str:
    token = tokens[idx]
    language = (token.info or "").strip().split(" ")[0].lower()
    if language == "mermaid":
        return diagram_block(token.content)
    if language == "schema":
        return schema_block(token.content)
    return code_block(token.content, language)


def _markdown_parser(*, math: bool, raw_html: bool) -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": raw_html}).enable(["table", "strikethrough"])
    # file:// links are rewritten or dropped by archive_href, never emitted.
    md.validateLink = lambda url: not re.match(r"\s*(?:javascript|vbscript|data):", url, re.I)
    if math:
        md.use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True)
        for name, display in (("math_inline", False), ("math_inline_double", True), ("math_block", True)):
            md.add_render_rule(
                name,
                lambda self, tokens, idx, options, env, display=display: math_block(
                    tokens[idx].content, display=display
                ),
            )
    md.add_render_rule("fence", _render_fence)
    md.add_render_rule("code_block", _render_fence)
    md.add_render_rule("table_open", lambda *_: '<div class="scroll"><table class="data">\n')
    md.add_render_rule("table_close", lambda *_: "</table></div>\n")
    return md


def _plain(token: Token) -> str:
    return "".join(c.content for c in token.children or [] if c.type in ("text", "code_inline"))


def render_markdown(
    text: str,
    *,
    dirname: str = "",
    id_prefix: str = "",
    drop_title: bool = False,
    raw_html: bool = True,
    math: bool = True,
) -> Document:
    if not text.strip():
        return Document("<p class='muted'>No content archived yet.</p>")
    md = _markdown_parser(math=math, raw_html=raw_html)
    env: dict[str, Any] = {}
    tokens = md.parse(text, env)

    # The page header already carries the week's title.
    if drop_title and tokens and tokens[0].type == "heading_open" and tokens[0].tag == "h1":
        tokens = tokens[3:]

    toc: list[tuple[int, str, str]] = []
    used: set[str] = set()
    for index, token in enumerate(tokens):
        if token.type == "inline":
            for child in token.children or []:
                if child.type != "link_open":
                    continue
                href = archive_href(str(child.attrGet("href") or ""), dirname)
                if href is None:
                    child.attrs.pop("href", None)
                else:
                    child.attrSet("href", href)
        if token.type != "heading_open":
            continue
        label = _plain(tokens[index + 1])
        base = id_prefix + (re.sub(r"[^\w]+", "-", label.lower()).strip("-") or "section")
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        token.attrSet("id", slug)
        anchor = Token("html_inline", "", 0)
        anchor.content = f'<a class="anchor" href="#{esc(slug)}" aria-label="Link to this section">#</a>'
        (tokens[index + 1].children or []).append(anchor)
        level = int(token.tag[1])
        if level in (2, 3):
            toc.append((level, slug, label))
    return Document(md.renderer.render(tokens, md.options, env), toc)


def brief_to_markdown(text: str) -> str:
    """Fence the plain-text parts of a platform brief.

    Briefs indent schemas and pseudo-code by two or more spaces and list sample
    records one JSON value per line. Markdown folds both into the surrounding
    paragraph, so they are fenced here first.
    """
    out: list[str] = []
    block: list[str] = []
    kind = ""
    in_fence = False

    def flush() -> None:
        nonlocal block, kind
        while block and not block[-1].strip():
            block.pop()
        if block:
            language = kind
            if kind == "text":
                filled = [line for line in block if line.strip()]
                if all(SCHEMA_LINE.match(line) for line in filled):
                    language, block = "schema", filled
                else:
                    margin = min(len(line) - len(line.lstrip()) for line in filled)
                    block = [line[margin:] for line in block]
            out.extend(["", f"```{language}", *block, "```", ""])
        block, kind = [], ""

    for line in text.splitlines():
        if line.startswith("```"):
            flush()
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        line_kind = (
            "text"
            if re.match(r"\s{2,}\S", line)
            else "json"
            if re.match(r'(\{"|\[")', line)
            else ""
        )
        if not line.strip() and kind == "text":
            block.append(line)
            continue
        if line_kind != kind:
            flush()
            # `class Handler:` opens the indented block that follows it.
            if line_kind == "text" and out and re.match(r"(class|def|for|if|while)\b.*:$", out[-1]):
                block.append(out.pop())
        if line_kind:
            kind = line_kind
            block.append(line)
        else:
            out.append(line)
    flush()
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Archive model
# ---------------------------------------------------------------------------


@dataclass
class Week:
    week_id: str
    dirname: str
    path: Path
    catalog: dict[str, Any] = field(default_factory=dict)
    challenge: dict[str, Any] = field(default_factory=dict)
    status: dict[str, Any] = field(default_factory=dict)

    @property
    def brief(self) -> dict[str, Any]:
        return self.challenge.get("brief") or {}

    @property
    def contract(self) -> dict[str, Any]:
        return self.challenge.get("contract") or {}

    @property
    def rules(self) -> dict[str, Any]:
        return self.challenge.get("rules") or {}

    @property
    def result(self) -> dict[str, Any]:
        return self.status.get("result") or {}

    @property
    def title(self) -> str:
        return self.catalog.get("title") or self.brief.get("title") or self.dirname

    @property
    def tagline(self) -> str:
        return self.catalog.get("tagline") or self.brief.get("tagline") or ""

    @property
    def shape(self) -> str:
        return (
            self.catalog.get("shape")
            or self.brief.get("shape")
            or self.contract.get("shape")
            or "stream"
        )

    @property
    def solved(self) -> bool:
        if "solved_on_platform" in self.catalog:
            return bool(self.catalog["solved_on_platform"])
        return bool(self.status.get("submitted") and self.result)

    @property
    def score(self) -> float | None:
        value = self.catalog.get("score")
        if value is None:
            value = self.result.get("score")
        return float(value) if value is not None else None

    @property
    def rank(self) -> int | None:
        value = self.catalog.get("rank")
        if value is None:
            value = self.result.get("rank")
        return int(value) if value is not None else None

    @property
    def participants(self) -> int | None:
        value = self.catalog.get("participants")
        if value is None:
            value = self.result.get("participants")
        return int(value) if value is not None else None

    @property
    def work(self) -> str:
        return str(self.catalog.get("work") or self.result.get("work") or "—")

    @property
    def runtime_s(self) -> float | None:
        val = self.catalog.get("runtime_s")
        if val is None:
            val = self.result.get("runtime_s")
        return float(val) if val is not None else None

    @property
    def href(self) -> str:
        return f"weeks/{self.dirname}/"

    @property
    def short_num(self) -> str:
        return self.dirname.replace("week-", "")

    def solution_path(self) -> Path | None:
        for name in ("solution.py", "solution.sql"):
            candidate = self.path / name
            if candidate.exists():
                return candidate
        return None


def load_catalog() -> dict[str, Any]:
    data = read_json(INDEX_PATH)
    return data if isinstance(data, dict) else {"weeks": []}


def load_weeks() -> tuple[dict[str, Any], list[Week]]:
    catalog = load_catalog()
    weeks: list[Week] = []
    for entry in catalog.get("weeks") or []:
        dirname = Path(entry.get("dir") or f"weeks/{slug_week_id(entry['week_id'])}").name
        path = WEEKS_DIR / dirname
        if not path.is_dir():
            continue
        week_id = entry.get("week_id") or week_id_from_dir(dirname)
        weeks.append(
            Week(
                week_id=week_id,
                dirname=dirname,
                path=path,
                catalog=entry,
                challenge=read_json(path / "challenge.json") or {},
                status=read_json(path / "artifacts" / "my_status.json") or {},
            )
        )
    weeks.sort(key=lambda w: w.dirname)
    return catalog, weeks


# ---------------------------------------------------------------------------
# Hazards
# ---------------------------------------------------------------------------

HAZARD_LABELS = {"handled": "handled", "missed": "got through", "unscored": "not scored"}


def hazard_state(hazard: dict[str, Any]) -> str:
    """Classify a revealed hazard.

    The platform reports handled=False for hazards with no scored records
    (rows that should never have been emitted). Those cost nothing measurable,
    so they are kept apart from the ones that really got through.
    """
    if hazard.get("handled") is True:
        return "handled"
    if hazard.get("handled") is False and (hazard.get("records") or 0) > 0:
        return "missed"
    return "unscored"


def survived(hazard: dict[str, Any]) -> float | None:
    """Share (0..100) of cells that came out right in records carrying the hazard."""
    value = hazard.get("survived_pct")
    if value is None or hazard_state(hazard) == "unscored":
        return None
    return max(0.0, min(100.0, float(value)))


def by_survival(hazards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(hazards, key=lambda h: (survived(h) is None, survived(h) or 0.0, str(h.get("key"))))


def week_hazards(week: Week) -> list[dict[str, Any]]:
    return by_survival(week.result.get("hazards") or [])


def unhandled_hazards(week: Week) -> list[dict[str, Any]]:
    return [h for h in week_hazards(week) if hazard_state(h) == "missed"]


def hazard_total(week: Week) -> int:
    return int(week.catalog.get("hazard_classes") or week.brief.get("hazard_classes") or 0)


def hazard_tip(hazard: dict[str, Any]) -> str:
    share = survived(hazard)
    state = HAZARD_LABELS[hazard_state(hazard)]
    detail = f"{pct100(share)} survived, {state}" if share is not None else state
    return f"{hazard.get('label') or hazard.get('key')}\n{detail}"


def hazard_summary(week: Week) -> str:
    return count_hazards(week_hazards(week))


def count_hazards(hazards: list[dict[str, Any]]) -> str:
    counts = {state: sum(hazard_state(h) == state for h in hazards) for state in HAZARD_LABELS}
    text = f"{plural(len(hazards), 'hazard')}: {counts['handled']} handled, {counts['missed']} got through"
    return f"{text}, {counts['unscored']} not scored" if counts["unscored"] else text


def hazard_bars(hazards: list[dict[str, Any]]) -> str:
    return "".join(
        f'<i class="{hazard_state(h)}" style="--v:{survived(h) or 0:.1f}" data-tip="{esc(hazard_tip(h))}"></i>'
        for h in hazards
    )


def hazard_strip(week: Week) -> str:
    """One bar per hazard, as tall as its survival rate."""
    hazards = week_hazards(week)
    if hazards:
        return (
            f'<a class="strip" href="{week.href}results.html" aria-label="{esc(hazard_summary(week))}">'
            f"{hazard_bars(hazards)}</a>"
        )
    total = hazard_total(week)
    if not total:
        return ""
    return (
        f'<span class="strip unplayed-strip" role="img" aria-label="{plural(total, "hazard class")[:-1]}es, not attempted" '
        f'data-tip="{total} hazard classes\nnot attempted">{"<i></i>" * total}</span>'
    )


def hazard_figure(week: Week) -> str:
    """The large version of the strip. Every bar links to its row in the table below."""
    hazards = week_hazards(week)
    if not hazards:
        return ""
    bars = "".join(
        f'<a class="{hazard_state(h)}" href="#h-{esc(h.get("key"))}" style="--v:{survived(h) or 0:.1f}" '
        f'data-tip="{esc(hazard_tip(h))}" aria-label="{esc(hazard_tip(h).replace(chr(10), ", "))}"></a>'
        for h in hazards
    )
    return (
        '<figure class="skyline"><div class="skyline-plot">'
        '<span class="tick" style="--v:100">100%</span><span class="tick" style="--v:50">50%</span>'
        f'<div class="bars">{bars}</div></div>'
        f"<figcaption>{hazard_key()}</figcaption></figure>"
    )


def hazard_key(*, practice: bool = False) -> str:
    items = [("handled", "Handled"), ("missed", "Got through"), ("unscored", "Not scored")]
    if practice:
        items[2] = ("unscored", "Not scored or not attempted")
    marks = "".join(f'<span><i class="{cls}"></i>{label}</span>' for cls, label in items)
    return f'<p class="key">{marks}<span>Bar height: cells that survived the hazard</span></p>'


# ---------------------------------------------------------------------------
# Patterns: the same hazards, filed by idea instead of by week
# ---------------------------------------------------------------------------


@dataclass
class Question:
    """A real record to think about. `exact` questions reveal the scored answer."""

    week: str
    hazard: str
    text: str
    exact: bool


@dataclass
class Pattern:
    slug: str
    title: str
    stage: str
    summary: str
    hazards: list[str]
    questions: list[Question]
    body: str

    @property
    def href(self) -> str:
        return f"patterns/{self.slug}.html"


def load_patterns() -> list[Pattern]:
    """Read site/learn/patterns/NN-slug.md: `name: value` lines, `---`, then Markdown."""
    patterns = []
    for path in sorted((LEARN_DIR / "patterns").glob("*.md")):
        head, _, body = read_text(path).partition("\n---\n")
        fields: dict[str, str] = {}
        questions = []
        for line in head.splitlines():
            name, _, value = line.partition(": ")
            if name == "ask":
                kind, _, rest = value.partition(" ")
                source, _, text = rest.partition(" | ")
                week, _, hazard = source.partition("/")
                questions.append(Question(f"week-{week}", hazard, text, exact=kind == "="))
            else:
                fields[name] = value
        patterns.append(
            Pattern(
                slug=re.sub(r"^\d+-", "", path.stem),
                title=fields["title"],
                stage=fields["stage"],
                summary=fields["summary"],
                hazards=fields["hazards"].split(),
                questions=questions,
                body=body,
            )
        )
    return patterns


def pattern_index() -> dict[str, Pattern]:
    return {key: pattern for pattern in load_patterns() for key in pattern.hazards}


def pattern_link(hazard: dict[str, Any], patterns: dict[str, Pattern], prefix: str = "") -> str:
    pattern = patterns.get(str(hazard.get("key")))
    return f'<small>Pattern: <a href="{prefix}{pattern.href}">{esc(pattern.title)}</a></small>' if pattern else ""


def pattern_entries(pattern: Pattern, weeks: list[Week]) -> list[tuple[Week, dict[str, Any]]]:
    keys = set(pattern.hazards)
    entries = [(week, h) for week in weeks for h in week_hazards(week) if h.get("key") in keys]
    order = {"missed": 0, "handled": 1, "unscored": 2}
    return sorted(entries, key=lambda e: (order[hazard_state(e[1])], survived(e[1]) or 0.0, e[0].dirname))


# ---------------------------------------------------------------------------
# Page shell and shared pieces
# ---------------------------------------------------------------------------


def site_root() -> str:
    raw = os.environ.get("SITE_BASE_PATH", "").strip()
    if not raw or raw == "/":
        return "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    return raw.rstrip("/") + "/"


def rank_label(week: Week) -> str:
    if not week.rank:
        return "—"
    place = f'<b class="{"first" if week.rank == 1 else "place"}">{ordinal(week.rank)}</b>'
    return f"{place} of {week.participants}" if week.participants else place


def language_label(week: Week) -> str:
    return "Batch, SQL" if week.shape == "batch" else "Stream, Python"


def page_shell(
    *,
    title: str,
    description: str,
    body: str,
    weeks: list[Week],
    current: str = "",
    prefix: str = "",
    week_page: str = "",
    diagrams: bool = False,
    scripts: str = "",
) -> str:
    """Wrap a page body. week_page keeps the reader on the same tab when changing week."""

    def current_attr(key: str) -> str:
        return ' aria-current="page"' if key == current else ""

    rail = "".join(
        f'<a href="{prefix}{week.href}{week_page}"{current_attr(week.dirname)}'
        f'{"" if week.solved else " class=practice"} '
        f'aria-label="Week {int(week.short_num)}, {esc(week.title)}" '
        f'data-tip="{esc(week.title)}\n{esc(pct(week.score) if week.score is not None else "Practice")}">'
        f"{esc(week.short_num)}</a>"
        for week in weeks
    )
    mermaid = (
        f'\n  <script defer src="{MERMAID_SRC}" integrity="{MERMAID_SRI}" crossorigin="anonymous"></script>'
        if diagrams
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <link rel="icon" type="image/svg+xml" href="{prefix}assets/favicon.svg">
  <script>try{{var t=localStorage.getItem("ddw-theme");if(t)document.documentElement.dataset.theme=t}}catch(e){{}}</script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="{esc(FONTS_URL)}">
  <link rel="stylesheet" href="{prefix}assets/style.css">{mermaid}
  <script defer src="{prefix}assets/app.js"></script>{scripts}
</head>
<body>
  <a class="skip" href="#content">Skip to content</a>
  <header class="top">
    <a class="brand" href="{prefix}index.html">DataDriven Weekly</a>
    <nav class="rail" aria-label="Site">
      <a class="word" href="{prefix}index.html"{current_attr("home")}>Season</a>
      <a class="word" href="{prefix}start.html"{current_attr("start")}>Start here</a>
      <a class="word" href="{prefix}patterns.html"{current_attr("patterns")}>Patterns</a>
      {rail}
    </nav>
    <button type="button" class="theme" id="theme-toggle" aria-label="Switch color theme">
      <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7.25"/><path d="M10 2.75a7.25 7.25 0 0 1 0 14.5z"/></svg>
    </button>
  </header>
  <main id="content" class="form">
{body}
  </main>
  <footer class="foot">
    <p>A personal study archive. Not affiliated with <a href="{PLATFORM_URL}">DataDriven Weekly</a>, whose authors wrote the briefs.</p>
    <p><a href="{REPO_URL}">Source on GitHub</a></p>
  </footer>
</body>
</html>
"""


def filter_bar(
    target: str,
    *,
    noun: str,
    placeholder: str,
    options: list[tuple[str, str, int]],
    sorts: list[tuple[str, str]] | None = None,
) -> str:
    """Search, filter buttons and optional sort for the list with id `target`."""
    buttons = "".join(
        f'<button type="button" data-show="{esc(key)}" aria-pressed="{"true" if key == "all" else "false"}">'
        f"{esc(label)} <span>{count}</span></button>"
        for key, label, count in options
    )
    sort_html = ""
    if sorts:
        choices = "".join(f'<option value="{esc(key)}">{esc(label)}</option>' for key, label in sorts)
        sort_html = f'<label class="sort">Sort <select id="{target}-sort" data-sort>{choices}</select></label>'
    return (
        f'<div class="filter" data-filter-for="{target}" data-noun="{esc(noun)}" role="search">'
        f'<input id="{target}-search" type="search" placeholder="{esc(placeholder)}" '
        f'aria-label="{esc(placeholder)}" autocomplete="off" aria-keyshortcuts="/">'
        f'<div class="show" role="group" aria-label="Show">{buttons}</div>{sort_html}'
        '<output class="count" aria-live="polite"></output></div>'
    )


def empty_message(target: str, noun: str) -> str:
    return (
        f'<p class="empty" id="{target}-empty" hidden>No {esc(noun)} match. '
        '<button type="button" class="link" data-clear>Clear the filter</button></p>'
    )


def meter(value: float | None, state: str = "handled") -> str:
    if value is None:
        return '<span class="muted">—</span>'
    return f'<span class="meter {state}" style="--v:{value:.1f}"><b>{pct100(value)}</b><i></i></span>'


# ---------------------------------------------------------------------------
# Season and lessons
# ---------------------------------------------------------------------------


def ledger_row(week: Week) -> str:
    tags = f"{week.shape} {'scored' if week.solved else 'practice'}"
    search = f"{week.dirname} week {int(week.short_num)} {week.title} {week.tagline} {tags}".lower()
    if week.solved:
        facts = (
            f'<dl><div class="score"><dt>Score</dt><dd>{pct(week.score)}</dd></div>'
            f"<div><dt>Rank</dt><dd>{rank_label(week)}</dd></div>"
            f"<div><dt>Work</dt><dd>{esc(week.work)}</dd></div></dl>"
        )
    else:
        facts = '<p class="unplayed">Practice only</p>'
    return f"""
    <li data-tags="{esc(tags)}" data-q="{esc(search)}" data-week="{week.dirname}">
      <span class="no" aria-hidden="true">{esc(week.short_num)}</span>
      <div class="story">
        <h2><a href="{week.href}">{esc(week.title)}</a></h2>
        <p>{esc(week.tagline)}</p>
        <p class="shape">{language_label(week)}<span class="you" hidden></span></p>
      </div>
      {hazard_strip(week)}
      {facts}
    </li>"""


def render_home(catalog: dict[str, Any], weeks: list[Week]) -> str:
    scored = [w for w in weeks if w.solved]
    scores = [w.score for w in scored if w.score is not None]
    firsts = sum(w.rank == 1 for w in scored)
    measured = [h for w in weeks for h in week_hazards(w) if hazard_state(h) != "unscored"]
    missed = sum(hazard_state(h) == "missed" for h in measured)
    season = catalog.get("season_title") or "Season"

    lead = f"<b>{len(scored)} of {len(weeks)}</b> weeks scored blind."
    if scores:
        lead += f" <b>{pct(sum(scores) / len(scores))}</b> on average, with <b>{firsts}</b> first {'place' if firsts == 1 else 'places'}."
    if measured:
        lead += f' <b class="red">{missed} of {len(measured)}</b> hazards got through.'

    filters = filter_bar(
        "season",
        noun="weeks",
        placeholder="Search weeks",
        options=[
            ("all", "All", len(weeks)),
            ("scored", "Scored", len(scored)),
            ("practice", "Practice", len(weeks) - len(scored)),
            ("stream", "Stream", sum(w.shape == "stream" for w in weeks)),
            ("batch", "Batch", sum(w.shape == "batch" for w in weeks)),
        ],
    )
    body = f"""
    <header class="season-head">
      <h1>{esc(season)}</h1>
      <div>
        <p class="lead">{lead}</p>
        <p>Each week a feed arrives broken in ways the brief only hints at. This is every brief, the code sent back, the score it earned, and the hazards that slipped past.</p>
        <p class="actions"><a class="button" href="start.html">New here? Start here</a> <a href="patterns.html">Browse the patterns</a></p>
      </div>
    </header>
    <div class="bar-row">{filters}{hazard_key(practice=True)}</div>
    <ol class="ledger" id="season">{"".join(ledger_row(week) for week in weeks)}
    </ol>
    {empty_message("season", "weeks")}"""
    return page_shell(
        title=f"{season} · DataDriven Weekly archive",
        description=f"Briefs, solutions, scores and missed hazards from {len(weeks)} DataDriven Weekly data engineering challenges.",
        body=body,
        weeks=weeks,
        current="home",
    )


def render_lessons(catalog: dict[str, Any], weeks: list[Week]) -> str:
    season = catalog.get("season_title") or "Season"
    patterns = pattern_index()
    entries = [(week, hazard) for week in weeks for hazard in unhandled_hazards(week)]
    entries.sort(key=lambda e: (survived(e[1]) is None, survived(e[1]) or 0.0, e[0].dirname))
    rows = []
    for week, hazard in entries:
        threatens = ", ".join(hazard.get("threatens") or [])
        search = " ".join(
            str(part or "")
            for part in (week.dirname, week.title, week.shape, hazard.get("key"), hazard.get("label"), threatens, hazard.get("why"))
        ).lower()
        share = survived(hazard)
        rows.append(
            f'<tr data-tags="{esc(week.shape)}" data-q="{esc(search)}" data-week="{int(week.short_num)}" '
            f'data-survived="{share if share is not None else 101}" data-records="{hazard.get("records") or 0}">'
            f'<td data-l="Hazard"><a class="strong" href="{week.href}results.html#h-{esc(hazard.get("key"))}">{esc(hazard.get("label"))}</a>'
            f"<code>{esc(hazard.get('key'))}</code></td>"
            f'<td data-l="Survived">{meter(share, "missed")}</td>'
            f'<td data-l="Week"><a href="{week.href}">{esc(week.short_num)} {esc(week.title)}</a><small>{language_label(week)}</small></td>'
            f'<td data-l="Records" class="n">{num(hazard.get("records"))}</td>'
            f'<td data-l="Why it happens">{esc(hazard.get("why") or "—")}'
            f"{f'<small>Threatens <code>{esc(threatens)}</code></small>' if threatens else ''}"
            f"{pattern_link(hazard, patterns)}</td></tr>"
        )
    count = len(entries)
    stream = sum(week.shape == "stream" for week, _ in entries)
    scored_weeks = len({week.dirname for week, _ in entries})
    table = (
        filter_bar(
            "lessons",
            noun="hazards",
            placeholder="Search hazards",
            options=[("all", "All", count), ("stream", "Stream", stream), ("batch", "Batch", count - stream)],
            sorts=[("survived", "Worst survival first"), ("records", "Most records first"), ("week", "By week")],
        )
        + '<table class="data stack" id="lessons"><thead><tr><th>Hazard</th><th>Survived</th><th>Week</th>'
        f'<th class="n">Records</th><th>Why it happens</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
        + empty_message("lessons", "hazards")
        if rows
        else "<p class='muted'>No scored hazards are archived yet.</p>"
    )
    body = f"""
    <header class="page-head">
      <h1>Lessons learned</h1>
      <p class="lead"><b class="red">{plural(count, "hazard")}</b> got through across <b>{plural(scored_weeks, "scored week")}</b>. Read this before freezing the next submission, or see them <a href="patterns.html">grouped by pattern</a>.</p>
    </header>
    <section class="wide">{table}</section>"""
    return page_shell(
        title=f"Lessons learned · {season}",
        description=f"{plural(count, 'hazard')} that got through on scored DataDriven Weekly challenges, and why each one happens.",
        body=body,
        weeks=weeks,
        current="patterns",
    )


# ---------------------------------------------------------------------------
# Learning pages
# ---------------------------------------------------------------------------


def render_start(weeks: list[Week]) -> str:
    guide = render_markdown(read_text(LEARN_DIR / "start.md"))
    toc = [entry for entry in guide.toc if entry[0] == 2]
    easiest = sorted((w for w in weeks if hazard_total(w)), key=lambda w: (hazard_total(w), w.dirname))
    picks = "".join(
        f'<li><a href="{week.href}">{esc(week.short_num)} {esc(week.title)}</a>'
        f"<span>{language_label(week)}. {hazard_total(week)} hazards, the fewest of its kind.</span></li>"
        for week in (next((w for w in easiest if w.shape == shape), None) for shape in ("stream", "batch"))
        if week
    )
    body = f"""
    <header class="page-head">
      <h1>Start here</h1>
      <p class="lead">Learn to clean real-world data by trying it, one broken feed at a time. No account, nothing to install.</p>
    </header>
    <div class="split doc"><article class="prose">{guide.html}</article>
      <div class="side">
        <h2>Good first weeks</h2>
        <ul class="picks">{picks}</ul>
        {toc_rail(toc)}
      </div>
    </div>"""
    return page_shell(
        title="Start here · DataDriven Weekly archive",
        description="How a DataDriven Weekly challenge works, how it is scored, and how to learn from this archive.",
        body=body,
        weeks=weeks,
        current="start",
    )


def render_patterns(weeks: list[Week]) -> str:
    patterns = load_patterns()
    filed = {key for pattern in patterns for key in pattern.hazards}
    sections = []
    total = 0
    for stage in dict.fromkeys(pattern.stage for pattern in patterns):
        rows = []
        for pattern in (p for p in patterns if p.stage == stage):
            entries = pattern_entries(pattern, weeks)
            total += len(entries)
            hazards = by_survival([h for _, h in entries])
            missed = sum(hazard_state(h) == "missed" for h in hazards)
            measured = sum(hazard_state(h) != "unscored" for h in hazards)
            seen = plural(len({week.dirname for week, _ in entries}), "week")
            # Extra rows cost points as a total, so no single hazard is marked for them.
            tally = f"<b>{missed} of {measured}</b> got through" if measured else "<b>Not marked one by one</b> Extra rows cost points"
            rows.append(
                f"""
    <li>
      <span class="no" aria-hidden="true">{len(hazards)}</span>
      <div class="story">
        <h3><a href="{pattern.href}">{esc(pattern.title)}</a></h3>
        <p>{esc(pattern.summary)}</p>
      </div>
      <span class="strip" role="img" aria-label="{esc(count_hazards(hazards))}">{hazard_bars(hazards)}</span>
      <p class="tally">{tally}, seen in {seen}</p>
    </li>"""
            )
        sections.append(f'<h2 class="stage">{esc(stage)}</h2><ol class="ledger">{"".join(rows)}</ol>')
    unfiled = sum(h.get("key") not in filed for w in weeks for h in week_hazards(w))
    note = f'<p class="empty">{plural(unfiled, "newer hazard")} not filed under a pattern yet.</p>' if unfiled else ""
    body = f"""
    <header class="page-head">
      <h1>Patterns</h1>
      <p class="lead"><b>{total} hazards</b> sound like a lot to remember. They are <b>{len(patterns)} ideas</b>, met again and again. Learn these and most feeds hold few surprises.</p>
      <p class="actions"><a href="lessons.html">See only the ones that got through</a></p>
    </header>
    <div class="bar-row">{hazard_key()}</div>
    {"".join(sections)}{note}"""
    return page_shell(
        title="Patterns · DataDriven Weekly archive",
        description=f"{len(patterns)} patterns behind {total} data quality hazards, each with real records and a working fix.",
        body=body,
        weeks=weeks,
        current="patterns",
    )


def inline_markdown(text: str) -> str:
    return _markdown_parser(math=False, raw_html=False).renderInline(text)


def hazard_record(hazard: dict[str, Any]) -> str:
    """The raw record the platform kept for a hazard, from a miss or from a win."""
    return str((hazard.get("example") or {}).get("raw") or (hazard.get("win") or {}).get("raw") or "")


def pattern_question(question: Question, weeks: list[Week]) -> str:
    week = next((w for w in weeks if w.dirname == question.week), None)
    hazard = next((h for h in week_hazards(week) if h.get("key") == question.hazard), None) if week else None
    if not week or not hazard or not hazard_record(hazard):
        return ""
    answer = ""
    if question.exact:
        value = json.dumps((hazard.get("example") or {}).get("expected"), ensure_ascii=False)
        answer = f'<p class="answer"><code>{esc(value)}</code></p>'
    why = f"<p>{esc(hazard.get('why'))}</p>" if not question.exact else ""
    return (
        f'<li><p class="ask">{inline_markdown(question.text)}</p>'
        f'<pre class="raw" tabindex="0">{esc(hazard_record(hazard))}</pre>'
        f"<details><summary>Show the answer</summary>{answer}{why}"
        f'<p class="muted">From week {int(week.short_num)}, <a href="../{week.href}">{esc(week.title)}</a></p></details></li>'
    )


def render_pattern(pattern: Pattern, patterns: list[Pattern], weeks: list[Week]) -> str:
    entries = pattern_entries(pattern, weeks)
    lesson = render_markdown(pattern.body, math=False)
    questions = "".join(pattern_question(q, weeks) for q in pattern.questions)
    rows = "".join(
        f'<tr><td data-l="Hazard"><a class="strong" href="../{week.href}results.html#h-{esc(h.get("key"))}">{esc(h.get("label"))}</a></td>'
        f'<td data-l="Outcome"><span class="state {hazard_state(h)}">{HAZARD_LABELS[hazard_state(h)]}</span></td>'
        f'<td data-l="Week">{esc(week.short_num)} {esc(week.title)}</td><td data-l="Why it happens">{esc(h.get("why") or "—")}</td></tr>'
        for week, h in entries
    )
    index = patterns.index(pattern)
    links = ""
    if index:
        links += f'<a rel="prev" href="{patterns[index - 1].slug}.html"><small>Previous pattern</small>{esc(patterns[index - 1].title)}</a>'
    if index < len(patterns) - 1:
        links += f'<a rel="next" href="{patterns[index + 1].slug}.html"><small>Next pattern</small>{esc(patterns[index + 1].title)}</a>'
    body = f"""
    <header class="page-head">
      <p><a href="../patterns.html">Patterns</a> / {esc(pattern.stage)}</p>
      <h1>{esc(pattern.title)}</h1>
      <p class="lead">{esc(pattern.summary)}</p>
    </header>
    <div class="split pattern"><article class="prose">{lesson.html}</article>
      {f'<aside class="quiz"><h2>Can you tell?</h2><p>Real records. Decide before you look.</p><ol>{questions}</ol></aside>' if questions else ""}
    </div>
    <section class="wide"><h2>Where it came up</h2><p>{esc(count_hazards([h for _, h in entries]))}.</p>
      <table class="data stack" id="met"><thead><tr><th>Hazard</th><th>Outcome</th><th>Week</th><th>Why it happens</th></tr></thead><tbody>{rows}</tbody></table>
    </section>
    <nav class="pager" aria-label="Other patterns">{links}</nav>"""
    return page_shell(
        title=f"{pattern.title} · Patterns",
        description=pattern.summary,
        body=body,
        weeks=weeks,
        current="patterns",
        prefix="../",
    )


# ---------------------------------------------------------------------------
# Week pages
# ---------------------------------------------------------------------------

WEEK_TABS = [
    ("index.html", "Overview"),
    ("brief.html", "Brief"),
    ("try.html", "Try it"),
    ("solution.html", "Solution"),
    ("results.html", "Results"),
    ("notes.html", "Notes"),
]
# Tabs from here on give the answers away.
FIRST_ANSWER_TAB = "solution.html"


def week_facts(week: Week) -> str:
    cap = week.rules.get("runtime_cap_s")
    facts = []
    if week.solved:
        runtime = f"{week.runtime_s:,.1f}s" if week.runtime_s is not None else "—"
        facts += [
            ("Score", f"<b>{pct(week.score)}</b>"),
            ("Rank", rank_label(week)),
            ("Work", esc(week.work)),
            ("Runtime", f"{runtime} of {cap:,}s" if cap else runtime),
        ]
    else:
        facts.append(("Status", "Practice only"))
        if cap:
            facts.append(("Runtime cap", f"{cap:,}s"))
    facts.append(("Shape", language_label(week)))
    if week.rules.get("stream_rows"):
        facts.append(("Full scale", f"{num(week.rules['stream_rows'])} rows"))
    return '<dl class="facts">' + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts) + "</dl>"


def week_header(week: Week, page: str) -> str:
    tabs = "".join(
        ('<span class="answers">Answers</span>' if href == FIRST_ANSWER_TAB else "")
        + f'<a href="{href}"{" aria-current=page" if href == page else ""}>{label}</a>'
        for href, label in WEEK_TABS
    )
    tagline = f'<p class="lead">{esc(week.tagline)}</p>' if page == "index.html" else ""
    return f"""
    <header class="week-head">
      <h1><span class="no"><span class="sr">Week </span>{esc(week.short_num)}</span> {esc(week.title)}</h1>
      {tagline}
      {week_facts(week)}
      <nav class="tabs" aria-label="Pages for {esc(week.title)}">{tabs}</nav>
    </header>"""


def week_pager(week: Week, weeks: list[Week], page: str) -> str:
    index = next((i for i, w in enumerate(weeks) if w.dirname == week.dirname), -1)
    links = []
    if index > 0:
        other = weeks[index - 1]
        links.append(f'<a rel="prev" href="../{other.dirname}/{page}"><small>Previous week</small>{esc(other.short_num)} {esc(other.title)}</a>')
    if 0 <= index < len(weeks) - 1:
        other = weeks[index + 1]
        links.append(f'<a rel="next" href="../{other.dirname}/{page}"><small>Next week</small>{esc(other.short_num)} {esc(other.title)}</a>')
    return f'<nav class="pager" aria-label="Adjacent weeks">{"".join(links)}</nav>' if links else ""


def week_shell(
    week: Week, weeks: list[Week], page: str, body: str, *, diagrams: bool = False, scripts: str = ""
) -> str:
    label = dict(WEEK_TABS)[page]
    name = f"Week {int(week.short_num)}: {week.title}"
    return page_shell(
        title=name if page == "index.html" else f"{label} · {name}",
        description=week.tagline or f"{label} for {name}",
        body=week_header(week, page) + body + week_pager(week, weeks, page),
        weeks=weeks,
        current=week.dirname,
        prefix="../../",
        week_page="" if page == "index.html" else page,
        diagrams=diagrams,
        scripts=scripts,
    )


def toc_rail(entries: list[tuple[int, str, str]]) -> str:
    if len(entries) < 2:
        return ""
    links = "".join(f'<a class="l{level}" href="#{esc(slug)}">{esc(label)}</a>' for level, slug, label in entries)
    return f'<nav class="toc" aria-label="On this page"><p>On this page</p>{links}</nav>'


def schema_table(columns: list[dict[str, Any]], *, output: bool = False) -> str:
    if not columns:
        return ""
    rows = []
    for col in columns:
        notes = col.get("requirements") or col.get("notes") or []
        notes = [notes] if isinstance(notes, str) else notes
        kind = (col.get("sql_type") or col.get("type")) if output else (col.get("type") or col.get("sql_type"))
        rule = ""
        if output:
            words = ["key"] if col.get("key") else []
            words.append("nullable" if col.get("nullable") else "not null")
            rule = f'<td data-l="Rule">{", ".join(words)}</td>'
        rows.append(
            f'<tr><td data-l="Column"><code>{esc(col.get("name"))}</code></td><td data-l="Type">{esc(kind)}</td>{rule}'
            f'<td data-l="Meaning"><span>{"<br>".join(esc(n) for n in notes) or "—"}</span></td></tr>'
        )
    head = "<th>Column</th><th>Type</th>" + ("<th>Rule</th>" if output else "") + "<th>Meaning</th>"
    return f'<div class="scroll"><table class="data schema stack"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def sample_table(headers: list[str], rows: list[Any], limit: int = 20) -> str:
    if not headers or not rows:
        return "<p class='muted'>No sample rows archived.</p>"
    body = []
    for row in rows[:limit]:
        values = [row.get(h) for h in headers] if isinstance(row, dict) else list(row) if isinstance(row, (list, tuple)) else [row]
        cells = "".join(
            "<td class='null'>null</td>" if v is None else f"<td>{esc(json.dumps(v) if isinstance(v, (bool, dict, list)) else v)}</td>"
            for v in values
        )
        body.append(f"<tr>{cells}</tr>")
    extra = f"<p class='muted'>Showing {limit} of {len(rows)} sample rows.</p>" if len(rows) > limit else ""
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    return (
        f'<div class="scroll" tabindex="0"><table class="data sample"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>{extra}"
    )


def render_samples(week: Week) -> str:
    brief = week.brief
    blocks = []
    for table in brief.get("input_tables") or []:
        columns = table.get("columns") or []
        facts = "".join(f"<li>{esc(n)}</li>" for n in table.get("notes") or [])
        blocks.append(
            f"<h3>Raw table <code>{esc(table.get('name'))}</code></h3>"
            + (f"<ul>{facts}</ul>" if facts else "")
            + schema_table(columns)
            + sample_table([c.get("name") for c in columns], table.get("rows") or [])
        )
    sample = brief.get("sample") or []
    if sample:
        lines = "\n".join(s if isinstance(s, str) else json.dumps(s, ensure_ascii=False) for s in sample)
        blocks.append("<h3>What arrives</h3>" + code_block(lines, "json"))
    expected = brief.get("sample_expected") or []
    if expected:
        headers = [c.get("name") for c in brief.get("output_schema") or []]
        if not headers and isinstance(expected[0], dict):
            headers = list(expected[0])
        blocks.append("<h3>What should come out</h3>" + sample_table(headers, expected))
    return "".join(blocks) or "<p class='muted'>No sample archived.</p>"


def takeaways_markdown(notes: str) -> str:
    """Body of the notes' "Key Takeaways" section, whatever its number."""
    match = re.search(r"^##\s+(?:\d+\.\s*)?Key Takeaways[^\n]*\n(?P<body>.*?)(?=^##\s|\Z)", notes, re.M | re.S | re.I)
    return match.group("body").strip() if match else ""


def week_path(week: Week) -> str:
    """The order to work through a week in, ending with the answers."""
    total = hazard_total(week)
    language = "SQL" if week.shape == "batch" else "Python"
    compare = (
        "The solution, what it scored and what went wrong. These give the answers away."
        if week.solved
        else "Nobody has solved this one here. The notes list the hazards to expect."
    )
    steps = [
        ("brief", "brief.html", "Read the brief", "What arrives, and what should come out."),
        ("guess", "try.html#guess", "Guess what is broken", f"It hides {total} kinds of problem. Write yours down first." if total else "Write it down first."),
        ("try", "try.html#write", "Try it", f"Write {language} on the page and run it against the sample."),
        ("compare", "solution.html" if week.solved else "notes.html", "Compare", compare),
    ]
    items = "".join(
        f'<li data-step="{key}"><a href="{href}">{title}</a><p>{text}</p></li>' for key, href, title, text in steps
    )
    return f'<h2>Work through it</h2><ol class="path" data-week="{week.dirname}">{items}</ol>'


def render_overview(week: Week, weeks: list[Week]) -> str:
    brief = week.brief
    notes = "".join(f"<li>{esc(n)}</li>" for n in brief.get("notes") or [])
    main = f"<section><h2>The job</h2><p class='large'>{inline_markdown(brief.get('story') or week.tagline)}</p>"
    if brief.get("warning"):
        main += f"<h2>The mess</h2><p class='large'>{inline_markdown(brief['warning'])}</p>"
    if notes:
        main += f"<h2>Notes that came with it</h2><ul>{notes}</ul>"
    main += "</section>"

    answers = ""
    if week_hazards(week):
        items = "".join(
            f'<li><a href="results.html#h-{esc(h.get("key"))}">{esc(h.get("label"))}</a>{meter(survived(h), "missed")}</li>'
            for h in unhandled_hazards(week)
        )
        answers += f"<h2>What got through</h2><p>{esc(hazard_summary(week))}.</p>"
        answers += f'<ul class="missed-list">{items}</ul>' if items else ""
    source = takeaways_markdown(read_text(week.path / "notes.md"))
    takeaways = render_markdown(source, dirname=week.dirname)
    if source:
        answers += f"<h2>What I took away</h2>{takeaways.html}"
    if answers:
        main += (
            '<section><details class="spoiler"><summary>Show what got through and what I took away</summary>'
            f"<div>{answers}</div></details></section>"
        )
    body = f'<div class="split"><div class="prose">{main}</div><aside class="side">{week_path(week)}</aside></div>'
    return week_shell(week, weeks, "index.html", body, diagrams=takeaways.has_diagram)


def render_brief(week: Week, weeks: list[Week]) -> str:
    brief = week.brief
    original = render_markdown(
        brief_to_markdown(read_text(week.path / "challenge.md")),
        dirname=week.dirname,
        id_prefix="brief-",
        drop_title=True,
        raw_html=False,
        math=False,
    )
    sections = [("output", "Output contract", f"<p>{esc(week.contract.get('output_rule') or '')}</p>" + schema_table(brief.get("output_schema") or [], output=True))]
    if brief.get("input_schema"):
        sections.append(("input", "Input contract", schema_table(brief["input_schema"])))
    sections.append(("sample", "Sample", f"<p>{esc(brief.get('sample_note') or week.contract.get('sample_rule') or '')}</p>" + render_samples(week)))
    sections.append(("original", "The brief as published", original.html))
    content = "".join(f'<section><h2 id="{sid}">{title}</h2>{inner}</section>' for sid, title, inner in sections)
    content = content.replace("<p></p>", "")
    toc = [(2, sid, title) for sid, title, _ in sections] + [(3, slug, label) for level, slug, label in original.toc if level == 2]
    body = f'<div class="split doc"><article class="prose brief">{content}</article>{toc_rail(toc)}</div>'
    return week_shell(week, weeks, "brief.html", body, diagrams=original.has_diagram)


def render_notes(week: Week, weeks: list[Week]) -> str:
    notes = render_markdown(read_text(week.path / "notes.md"), dirname=week.dirname, drop_title=True)
    body = f'<div class="split doc"><article class="prose">{notes.html}</article>{toc_rail(notes.toc)}</div>'
    return week_shell(week, weeks, "notes.html", body, diagrams=notes.has_diagram)


def sql_literal(value: Any) -> str:
    return "NULL" if value is None else "'" + str(value).replace("'", "''") + "'"


def sample_sql(week: Week) -> str:
    """A script that loads a batch week's sample tables into DuckDB."""
    statements = []
    for table in week.brief.get("input_tables") or []:
        columns = [str(c.get("name")) for c in table.get("columns") or []]
        declared = ", ".join(f'"{name}" TEXT' for name in columns)
        statements.append(f'CREATE TABLE "{table.get("name")}" ({declared});')
        rows = [
            "(" + ", ".join(sql_literal(v) for v in (row.values() if isinstance(row, dict) else row)) + ")"
            for row in table.get("rows") or []
        ]
        if rows:
            statements.append(f'INSERT INTO "{table.get("name")}" VALUES\n  ' + ",\n  ".join(rows) + ";")
    return "\n".join(statements) + "\n"


def sql_starter(week: Week) -> str:
    tables = [str(t.get("name")) for t in week.brief.get("input_tables") or []]
    columns = ",\n".join(f"  NULL AS {c.get('name')}" for c in week.brief.get("output_schema") or [])
    return f"-- One query that returns the finished table.\n-- You have: {', '.join(tables)}\nSELECT\n{columns}\nFROM {tables[0]}\nLIMIT 1\n"


def harder_records(week: Week) -> list[dict[str, Any]]:
    """Records the archived solution got wrong, each solvable from the record alone."""
    chosen = (read_json(LEARN_DIR / "exercises.json") or {}).get(week.dirname) or {}
    titles = {pattern.slug: pattern for pattern in load_patterns()}
    hazards = {h.get("key"): h.get("example") or {} for h in week_hazards(week)}
    return [
        {
            "title": item["title"],
            "raw": hazards[key]["raw"],
            "field": hazards[key]["field"],
            "want": json.dumps(hazards[key]["expected"], ensure_ascii=False),
            "pattern": titles[item["pattern"]].title,
            "link": f"../../{titles[item['pattern']].href}",
        }
        for key, item in chosen.items()
        if hazards.get(key, {}).get("raw")
    ]


def exercise(week: Week) -> dict[str, Any]:
    """Everything the page needs to run and mark an attempt."""
    brief = week.brief
    batch = week.shape == "batch"
    task: dict[str, Any] = {
        "week": week.dirname,
        "language": "sql" if batch else "python",
        "columns": [
            {"name": c.get("name"), "type": c.get("sql_type") or c.get("type"), "scale": c.get("scale"), "key": bool(c.get("key"))}
            for c in brief.get("output_schema") or []
        ],
    }
    expected = brief.get("sample_expected") or []
    if batch:
        return task | {"expected": expected, "setup": sample_sql(week), "starter": sql_starter(week), "harder": []}
    # Cells travel as JSON text so that 5, 5.0 and "5" stay different.
    return task | {
        "expected": [{k: json.dumps(v, ensure_ascii=False) for k, v in row.items()} for row in expected],
        "sample": brief.get("sample") or [],
        "starter": (brief.get("starter_code") or "").strip() + "\n",
        "harder": harder_records(week),
    }


def guess_check(week: Week) -> str:
    """The week's hazards by pattern, to hold a guess against."""
    if not week_hazards(week):
        return (
            f"<p>This week was never solved here, so its {hazard_total(week)} hazard classes were not revealed. "
            'The <a href="notes.html">notes</a> list the ones the brief hints at.</p>'
        )
    patterns = pattern_index()
    groups: dict[str, list[str]] = {}
    links: dict[str, str] = {}
    for hazard in sorted(week_hazards(week), key=lambda h: str(h.get("label"))):
        pattern = patterns.get(str(hazard.get("key")))
        title = pattern.title if pattern else "Not filed yet"
        links[title] = f'<a href="../../{pattern.href}">{esc(title)}</a>' if pattern else esc(title)
        groups.setdefault(title, []).append(
            f'<li><a href="results.html#h-{esc(hazard.get("key"))}">{esc(hazard.get("label"))}</a></li>'
        )
    order = {p.title: i for i, p in enumerate(load_patterns())}
    items = "".join(
        f"<div><h3>{links[title]}</h3><ul>{''.join(groups[title])}</ul></div>"
        for title in sorted(groups, key=lambda t: order.get(t, 99))
    )
    return (
        f"<details class='spoiler'><summary>Show all {len(week_hazards(week))} hazards</summary>"
        f"<div class='groups'>{items}</div></details>"
    )


def render_try(week: Week, weeks: list[Week]) -> str:
    task = exercise(week)
    batch = week.shape == "batch"
    if batch:
        intro = (
            "Write one query that returns the finished table. All the sample rows are loaded at once. "
            "On the platform old nights are deleted, so the real thing also needs a schedule that saves them."
        )
        arrives = "".join(
            f"<h4><code>{esc(t.get('name'))}</code></h4>{sample_table([c.get('name') for c in t.get('columns') or []], t.get('rows') or [], limit=1000)}"
            for t in week.brief.get("input_tables") or []
        )
    else:
        intro = (
            "<code>process</code> gets one raw line and returns a list of rows. "
            "<code>finalize</code> runs once at the end, for rows you held back."
        )
        arrives = code_block("\n".join(task["sample"]), "json")
    wanted = "".join(
        f"<tr><td data-l='Column'><code>{esc(c.get('name'))}</code><small>{esc(str(c.get('type') or c.get('sql_type')).lower())}</small></td><td data-l='Rule'><span>{'<br>'.join(esc(n) for n in c.get('notes') or c.get('requirements') or [])}</span></td></tr>"
        for c in week.brief.get("output_schema") or []
    )
    harder = ""
    if task["harder"]:
        harder = f"""
    <section class="wide" id="harder">
      <h2>Harder records</h2>
      <p>The sample is polite. These {len(task["harder"])} records come from the full data, and the solution kept in this archive got every one of them wrong. Each is run on its own.</p>
      <p><button type="button" class="button" id="run-harder">Run on the harder records</button></p>
      <div id="harder-output" aria-live="polite"></div>
    </section>"""
    done = "Now try the harder records below." if harder else "Now open the solution and compare."
    language = "SQL" if batch else "Python"
    data = json.dumps(task, ensure_ascii=False).replace("</", "<\\/")
    body = f"""
    <section class="wide" id="guess">
      <h2>What do you expect to be broken?</h2>
      <p>Read the <a href="brief.html">brief</a>, then write your list here. It stays in this browser.</p>
      <textarea id="guess-text" rows="4" aria-label="Your guesses" placeholder="Dates in two formats? Ids with spaces? The same record twice?"></textarea>
    </section>
    <section class="wide" id="write">
      <h2>Write it</h2>
      <p>{intro}</p>
      <div class="bench">
        <div class="spec">
          <h3>What should come out</h3>
          <table class="data stack"><tbody>{wanted}</tbody></table>
          <h3>What arrives</h3>
          {arrives}
        </div>
        <div class="editor">
          <label for="code">Your {language}</label>
          <textarea id="code" rows="22" spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off" aria-describedby="code-help"></textarea>
          <p class="actions"><button type="button" class="button" id="run">Run on the sample</button>
            <button type="button" class="link" id="reset">Start over</button>
            <span id="status" role="status"></span></p>
          <p class="muted" id="code-help">Runs in your browser, and your code is saved here. Ctrl or ⌘ with Enter runs it. Press Escape before Tab to leave the editor.</p>
        </div>
      </div>
      <div id="output" aria-live="polite"></div>
      <p id="next" hidden><b>The sample passes.</b> {done}</p>
    </section>{harder}
    <section class="wide" id="check">
      <h2>Check your guesses</h2>
      {guess_check(week)}
    </section>
    <script type="application/json" id="task">{data}</script>"""
    return week_shell(
        week, weeks, "try.html", body, scripts='\n  <script type="module" src="../../assets/try.js"></script>'
    )


def code_outline(code: str, language: str) -> list[tuple[int, str, str]]:
    """(line, name, first line of its description) for each part of a solution."""
    if language == "sql":
        return [
            (number, match[1], "")
            for number, line in enumerate(code.splitlines(), start=1)
            if (match := re.match(r"--\s*task:\s*(\S+)", line))
        ]
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    parts = []
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    for node in tree.body:
        if isinstance(node, kinds):
            parts.append((node.lineno, node.name, node))
        if isinstance(node, ast.ClassDef):
            parts += [(n.lineno, f"{node.name}.{n.name}", n) for n in node.body if isinstance(n, kinds)]
    return [(line, name, (ast.get_docstring(n) or "").split("\n")[0]) for line, name, n in parts]


def render_solution(week: Week, weeks: list[Week]) -> str:
    path = week.solution_path()
    starter = (week.brief.get("starter_code") or "").strip()
    if path is None:
        body = '<section class="wide"><p class="muted">No solution file archived.</p></section>'
        return week_shell(week, weeks, "solution.html", body)
    code = read_text(path)
    language = "sql" if path.suffix == ".sql" else "python"
    lines = len(code.rstrip().splitlines())
    status = "" if week.solved else "<span>Starter code. This week was not submitted.</span>"
    parts = code_outline(code, language) if week.solved else []
    outline = ""
    if len(parts) > 1:
        items = "".join(
            f'<li><a href="#L-{line}"><code>{esc(name)}</code></a>{f" <span>{esc(text)}</span>" if text else ""}</li>'
            for line, name, text in parts
        )
        design = next(
            (slug for _, slug, label in render_markdown(read_text(week.path / "notes.md"), drop_title=True).toc if "Solution Arch" in label),
            "",
        )
        reasons = f' <a href="notes.html#{esc(design)}">Read why it is built this way</a>' if design else ""
        outline = (
            f'<div class="outline"><details><summary>Find your way around: {plural(len(parts), "part")}</summary>'
            f"<ol>{items}</ol></details>{reasons}</div>"
        )
    listing = f"""
    <section class="listing" aria-label="{esc(path.name)}">
      <div class="listing-bar">
        <p><b>{esc(path.name)}</b><span>{plural(lines, "line")}</span>{status}</p>
        <p>
          <button type="button" id="wrap-toggle" aria-pressed="false">Wrap lines</button>
          <button type="button" id="copy-source">Copy</button>
          <a href="{REPO_URL}/blob/main/weeks/{week.dirname}/{path.name}">GitHub</a>
        </p>
      </div>
      {outline}
      <pre class="source" id="source" tabindex="0" style="--digits:{len(str(lines))}"><code>{highlight_code(code, language, line_ids=True)}</code></pre>
    </section>"""
    if starter and starter != code.strip():
        listing += f'<section class="wide"><details class="starter"><summary>The starter this began from</summary>{code_block(starter, language)}</details></section>'
    return week_shell(week, weeks, "solution.html", listing)


def score_breakdown(result: dict[str, Any]) -> str:
    """Show how right, wrong and penalty cells add up to the final points."""
    fields = result.get("fields") or []
    right, wrong, missed = (sum(f.get(k) or 0 for f in fields) for k in ("correct", "wrong", "missed"))
    points, possible = result.get("points") or 0, result.get("possible") or 0
    penalty = result.get("penalty_points") or 0
    if not possible:
        return ""
    parts = [f"<b>{num(points)}</b> of {num(possible)} points."]
    if right - wrong - penalty == points:
        parts.append(f"{num(right)} cells right, less {num(wrong)} wrong and {num(penalty)} in row penalties.")
    spurious, duplicate = result.get("rows_spurious") or 0, result.get("rows_duplicate") or 0
    if spurious or duplicate:
        parts.append(f"{plural(spurious, 'row')} should not exist, {num(duplicate)} repeated a key.")
    else:
        parts.append("No spurious or duplicate rows.")
    if result.get("keys_total"):
        parts.append(f"{num(result.get('keys_matched'))} of {num(result['keys_total'])} keys matched.")
    total = right + wrong + missed
    bar = ""
    if total:
        label = f"{num(right)} right, {num(missed)} missed, {num(wrong)} wrong"
        bar = cell_bar(right, missed, wrong, label)
        bar += (
            '<p class="key"><span><i class="handled"></i>' f"{num(right)} right</span>"
            f'<span><i class="unscored"></i>{num(missed)} missed</span><span><i class="missed"></i>{num(wrong)} wrong</span></p>'
        )
    return f'<p class="lead">{" ".join(parts)}</p>{bar}'


def cell_bar(right: int, missed: int, wrong: int, label: str) -> str:
    segments = "".join(
        f'<i class="{cls}" style="flex-grow:{count}"></i>'
        for cls, count in (("handled", right), ("unscored", missed), ("missed", wrong))
        if count
    )
    return f'<span class="cells" role="img" aria-label="{esc(label)}" data-tip="{esc(label.replace(", ", chr(10)))}">{segments}</span>'


def field_table(fields: list[dict[str, Any]]) -> str:
    if not fields:
        return "<p class='muted'>No per-field scores archived.</p>"
    rows = []
    for fld in fields:
        right, wrong, missed = (fld.get(k) or 0 for k in ("correct", "wrong", "missed"))
        possible = fld.get("possible") or 0
        label = f"{num(right)} right, {num(missed)} missed, {num(wrong)} wrong"
        rows.append(
            f"<tr><td data-l='Field'><code>{esc(fld.get('name'))}</code></td>"
            f"<td data-l='Accuracy' class='n'><b>{pct(right / possible) if possible else '—'}</b></td>"
            f"<td data-l='Cells'>{cell_bar(right, missed, wrong, label)}</td>"
            f"<td data-l='Right' class='n'>{num(right)}</td><td data-l='Missed' class='n'>{num(missed)}</td>"
            f"<td data-l='Wrong' class='n{' red' if wrong else ''}'>{num(wrong)}</td></tr>"
        )
    return (
        '<table class="data stack fields"><thead><tr><th>Field</th><th class="n">Accuracy</th><th>Cells</th>'
        f'<th class="n">Right</th><th class="n">Missed</th><th class="n">Wrong</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


def hazard_example(example: Any) -> str:
    if not isinstance(example, dict) or not any(example.get(k) is not None for k in ("raw", "expected", "got")):
        return ""
    raw = example.get("raw")
    raw = json.dumps(raw, ensure_ascii=False) if isinstance(raw, (dict, list)) else str(raw or "")
    cell = f"<code>{esc(example.get('field'))}</code> " if example.get("field") else ""
    want, got = (esc(json.dumps(example.get(k), ensure_ascii=False)) for k in ("expected", "got"))
    return (
        "<details><summary>Failing example</summary>"
        f"<p>{cell}should be <code>{want}</code>, came out <code class='red'>{got}</code></p>"
        f"{f'<pre class=raw tabindex=0>{esc(raw)}</pre>' if raw else ''}</details>"
    )


def hazard_table(hazards: list[dict[str, Any]]) -> str:
    patterns = pattern_index()
    order = {"missed": 0, "handled": 1, "unscored": 2}
    ordered = sorted(by_survival(hazards), key=lambda h: order[hazard_state(h)])
    rows = []
    for hazard in ordered:
        state = hazard_state(hazard)
        threatens = ", ".join(hazard.get("threatens") or [])
        search = " ".join(str(hazard.get(k) or "") for k in ("key", "label", "why")) + " " + threatens
        rate = f"Rate {hazard['rate_pct']:g}%" if hazard.get("rate_pct") else ""
        rows.append(
            f'<tr id="h-{esc(hazard.get("key"))}" data-tags="{state}" data-q="{esc(search.lower())}">'
            f'<td data-l="Hazard"><b class="strong">{esc(hazard.get("label"))}</b><code>{esc(hazard.get("key"))}</code></td>'
            f'<td data-l="Outcome"><span class="state {state}">{HAZARD_LABELS[state]}</span></td>'
            f'<td data-l="Survived">{meter(survived(hazard), state)}</td>'
            f'<td data-l="Records" class="n">{num(hazard.get("records"))}<small>{rate}</small></td>'
            f'<td data-l="Why it happens">{esc(hazard.get("why") or "—")}'
            f"{f'<small>Threatens <code>{esc(threatens)}</code></small>' if threatens else ''}"
            f"{pattern_link(hazard, patterns, '../../')}{hazard_example(hazard.get('example'))}</td></tr>"
        )
    counts = {state: sum(hazard_state(h) == state for h in ordered) for state in HAZARD_LABELS}
    options = [("all", "All", len(ordered)), ("missed", "Got through", counts["missed"]), ("handled", "Handled", counts["handled"])]
    if counts["unscored"]:
        options.append(("unscored", "Not scored", counts["unscored"]))
    return (
        filter_bar("hazards", noun="hazards", placeholder="Search hazards", options=options)
        + '<table class="data stack" id="hazards"><thead><tr><th>Hazard</th><th>Outcome</th><th>Survived</th>'
        f'<th class="n">Records</th><th>Why it happens</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
        + empty_message("hazards", "hazards")
    )


def submissions_table(submissions: list[dict[str, Any]]) -> str:
    rows = "".join(
        f"<tr><td data-l='Submission'>#{esc(sub.get('submission_id'))}</td><td data-l='Sent'>{timestamp(sub.get('submitted_at'))}</td>"
        f"<td data-l='Sanity check'>{esc(sub.get('sanity_status') or '—')}</td>"
        f"<td data-l='Counted'>{'yes' if sub.get('counts_for_run') else 'no'}</td></tr>"
        for sub in submissions
    )
    return (
        '<table class="data stack"><thead><tr><th>Submission</th><th>Sent</th><th>Sanity check</th><th>Counted</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


def render_results(week: Week, weeks: list[Week]) -> str:
    result = week.result
    sections = []
    if not week.status.get("submitted"):
        sections.append("<p class='lead'>Kept for practice. Nothing was submitted, so there is no score.</p>")
    elif not result:
        sections.append("<p class='lead'>Submitted, but the scored result is not archived yet.</p>")
    else:
        sections.append(
            score_breakdown(result)
            + '<p class="actions"><a href="../../start.html#how-scoring-works">How scoring works</a></p>'
        )
        sections.append(f"<h2>Field accuracy</h2>{field_table(result.get('fields') or [])}")
        if result.get("hazards"):
            sections.append(f"<h2>Hazards</h2><p>{esc(hazard_summary(week))}.</p>{hazard_figure(week)}{hazard_table(result['hazards'])}")
    if week.status.get("submissions"):
        sections.append(f"<h2>Submissions</h2>{submissions_table(week.status['submissions'])}")
    body = "".join(f'<section class="wide">{section}</section>' for section in sections)
    return week_shell(week, weeks, "results.html", body)


def render_404(weeks: list[Week]) -> str:
    root = site_root()
    body = f"""
    <header class="page-head">
      <h1>No such page</h1>
      <p class="lead">Nothing is archived at this address. <a href="{root}index.html">Go to the season</a>.</p>
    </header>"""
    return page_shell(
        title="Not found · DataDriven Weekly archive",
        description="This page is not in the archive.",
        body=body,
        weeks=weeks,
        prefix=root,
    )


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build(out_dir: Path = DEFAULT_OUT) -> Path:
    catalog, weeks = load_weeks()
    season = catalog.get("season_title") or "Season"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    assets = out_dir / "assets"
    assets.mkdir(parents=True)
    for source in sorted(STATIC_DIR.iterdir()):
        if source.is_file():
            shutil.copy2(source, assets / source.name)
    write(assets / "favicon.svg", FAVICON_SVG)

    write(out_dir / "index.html", render_home(catalog, weeks))
    write(out_dir / "lessons.html", render_lessons(catalog, weeks))
    write(out_dir / "start.html", render_start(weeks))
    write(out_dir / "patterns.html", render_patterns(weeks))
    patterns = load_patterns()
    for pattern in patterns:
        write(out_dir / pattern.href, render_pattern(pattern, patterns, weeks))
    write(out_dir / "404.html", render_404(weeks))
    write(out_dir / ".nojekyll", "")

    renderers = {
        "index.html": render_overview,
        "brief.html": render_brief,
        "try.html": render_try,
        "notes.html": render_notes,
        "solution.html": render_solution,
        "results.html": render_results,
    }
    for week in weeks:
        for name, renderer in renderers.items():
            write(out_dir / week.href / name, renderer(week, weeks))

    manifest = {
        "season_title": season,
        "weeks": [
            {
                "week_id": week.week_id,
                "dir": week.dirname,
                "title": week.title,
                "shape": week.shape,
                "solved_on_platform": week.solved,
                "score": week.score,
            }
            for week in weeks
        ],
    }
    write(out_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    return out_dir


def main() -> None:
    out = build()
    print(f"Built review site at {out}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build the DataDriven Weekly review site from the weeks/ archive."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import markdown
from pygments.formatters import HtmlFormatter

ROOT = Path(__file__).resolve().parents[1]
WEEKS_DIR = ROOT / "weeks"
INDEX_PATH = WEEKS_DIR / "index.json"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_OUT = ROOT / "_site"

MD_EXTENSIONS = ["tables", "fenced_code", "sane_lists", "toc", "codehilite"]
MD_CONFIG = {"codehilite": {"guess_lang": False, "css_class": "codehilite"}}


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
    if value is None:
        return "—"
    return f"{value * 100:.2f}%"


def num(value: Any, digits: int | None = None) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, float) and digits is not None:
        return f"{value:.{digits}f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


MERMAID_FENCE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL)


def rewrite_archive_links(rendered: str) -> str:
    rendered = re.sub(
        r'href="file://[^"]*/(solution\.(?:py|sql))(?:#[^"]*)?"',
        'href="solution.html"',
        rendered,
    )
    rendered = re.sub(r'href="(?:\./)?solution\.(?:py|sql)"', 'href="solution.html"', rendered)
    rendered = re.sub(r'href="(?:\./)?challenge\.md"', 'href="brief.html"', rendered)
    rendered = re.sub(r'href="(?:\./)?notes\.md"', 'href="notes.html"', rendered)
    return rendered


def render_markdown(text: str) -> str:
    if not text.strip():
        return "<p class='muted'>No content archived yet.</p>"
    diagrams: list[str] = []

    def stash_mermaid(match: re.Match[str]) -> str:
        diagrams.append(match.group(1).strip("\n"))
        return f"\n\nMERMAIDPLACEHOLDER{len(diagrams) - 1}\n\n"

    rendered = markdown.markdown(
        MERMAID_FENCE.sub(stash_mermaid, text),
        extensions=MD_EXTENSIONS,
        extension_configs=MD_CONFIG,
        output_format="html5",
    )
    for index, diagram in enumerate(diagrams):
        block = f'<pre class="mermaid">{esc(diagram)}</pre>'
        rendered = rendered.replace(f"<p>MERMAIDPLACEHOLDER{index}</p>", block)
        rendered = rendered.replace(f"MERMAIDPLACEHOLDER{index}", block)
    return rewrite_archive_links(rendered)


def highlight_code(code: str, language: str) -> str:
    fence = "sql" if language == "sql" else "python"
    return render_markdown(f"```{fence}\n{code.rstrip()}\n```")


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
        return (
            self.catalog.get("title")
            or self.brief.get("title")
            or self.dirname
        )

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
    def href(self) -> str:
        return f"weeks/{self.dirname}/"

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


def prefix_for(depth: int) -> str:
    return "" if depth == 0 else "../" * depth


def site_root() -> str:
    raw = os.environ.get("SITE_BASE_PATH", "").strip()
    if not raw or raw == "/":
        return "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    return raw.rstrip("/") + "/"


def page_shell(
    *,
    title: str,
    body: str,
    depth: int,
    current: str,
    weeks: list[Week],
    season_title: str,
    root: str | None = None,
) -> str:
    prefix = prefix_for(depth) if root is None else root
    nav_weeks = "\n".join(
        (
            f'<a class="nav-week{" is-current" if current == week.dirname else ""}" '
            f'href="{prefix}{week.href}">{esc(week.dirname.replace("week-", ""))} · {esc(week.title)}</a>'
        )
        for week in weeks
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="Personal study archive of DataDriven Weekly challenges.">
  <link rel="stylesheet" href="{prefix}assets/style.css">
  <link rel="stylesheet" href="{prefix}assets/pygments.css">
</head>
<body>
  <a class="skip" href="#content">Skip to content</a>
  <div class="layout">
    <aside class="sidebar">
      <a class="brand" href="{prefix}index.html">
        <span class="brand-kicker">Study archive</span>
        <strong>DataDriven Weekly</strong>
        <span class="brand-season">{esc(season_title)}</span>
      </a>
      <nav class="side-nav" aria-label="Site">
        <a class="{'is-current' if current == 'home' else ''}" href="{prefix}index.html">Season overview</a>
        <a class="{'is-current' if current == 'lessons' else ''}" href="{prefix}lessons.html">Lessons learned</a>
      </nav>
      <nav class="week-nav" aria-label="Weeks">
        <p class="nav-label">Weeks</p>
        {nav_weeks}
      </nav>
      <p class="disclaimer">Personal review notes. Not affiliated with DataDriven Weekly.</p>
    </aside>
    <main id="content" class="content">
      {body}
    </main>
  </div>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
  <script src="{prefix}assets/app.js"></script>
</body>
</html>
"""


def chip(label: str, kind: str = "") -> str:
    cls = f"chip {kind}".strip()
    return f'<span class="{cls}">{esc(label)}</span>'


def metric(label: str, value: str) -> str:
    return f'<div class="metric"><span>{esc(label)}</span><strong>{esc(value)}</strong></div>'


def week_card(week: Week) -> str:
    status = "Solved on platform" if week.solved else "Practice archive"
    status_kind = "ok" if week.solved else "muted"
    rank = (
        f"{week.rank} / {week.participants}"
        if week.rank and week.participants
        else "—"
    )
    search = " ".join(
        [
            week.dirname,
            week.week_id,
            week.title,
            week.tagline,
            week.shape,
            status,
        ]
    ).lower()
    return f"""
    <a class="week-card" href="{week.href}" data-shape="{esc(week.shape)}" data-solved="{str(week.solved).lower()}" data-search="{esc(search)}">
      <div class="week-card-top">
        <span class="week-id">{esc(week.dirname)}</span>
        {chip(week.shape, "shape")}
        {chip(status, status_kind)}
      </div>
      <h2>{esc(week.title)}</h2>
      <p>{esc(week.tagline)}</p>
      <dl class="week-stats">
        <div><dt>Score</dt><dd>{esc(pct(week.score) if week.score is not None else "—")}</dd></div>
        <div><dt>Rank</dt><dd>{esc(rank)}</dd></div>
        <div><dt>Work</dt><dd>{esc(week.catalog.get("work") or week.result.get("work") or "—")}</dd></div>
      </dl>
    </a>
    """


def render_home(catalog: dict[str, Any], weeks: list[Week]) -> str:
    solved = [w for w in weeks if w.solved]
    scores = [w.score for w in solved if w.score is not None]
    avg = sum(scores) / len(scores) if scores else None
    golds = sum(1 for w in solved if w.rank == 1)
    season = catalog.get("season_title") or "Season"
    cards = "\n".join(week_card(week) for week in weeks)
    body = f"""
    <header class="hero">
      <p class="eyebrow">{esc(catalog.get("season_slug") or "season")}</p>
      <h1>{esc(season)}</h1>
      <p class="lede">A review desk for every archived week: the brief, the contract, the submitted solution, the score, and the hazards that got through.</p>
    </header>
    <section class="metrics">
      {metric("Archived weeks", str(len(weeks)))}
      {metric("Solved on platform", str(len(solved)))}
      {metric("Average score", pct(avg) if avg is not None else "—")}
      {metric("Gold finishes", str(golds))}
    </section>
    <section class="toolbar" aria-label="Filter weeks">
      <label class="search">
        <span>Search</span>
        <input id="week-search" type="search" placeholder="Title, week, stream, batch…">
      </label>
      <div class="filters" role="group" aria-label="Week filters">
        <button type="button" class="filter is-active" data-filter="all">All</button>
        <button type="button" class="filter" data-filter="stream">Stream</button>
        <button type="button" class="filter" data-filter="batch">Batch</button>
        <button type="button" class="filter" data-filter="solved">Solved</button>
        <button type="button" class="filter" data-filter="practice">Practice</button>
      </div>
    </section>
    <section class="week-grid" id="week-grid">
      {cards}
    </section>
    <p id="empty-filter" class="muted hidden">No weeks match that filter.</p>
    """
    return page_shell(
        title=f"{season} · DataDriven Weekly archive",
        body=body,
        depth=0,
        current="home",
        weeks=weeks,
        season_title=season,
    )


def unhandled_hazards(week: Week) -> list[dict[str, Any]]:
    hazards = week.result.get("hazards") or []
    missed = []
    for hazard in hazards:
        if hazard.get("handled") is False and (hazard.get("records") or 0) > 0:
            missed.append(hazard)
    missed.sort(key=lambda h: (h.get("survived_pct") is None, h.get("survived_pct") or 0))
    return missed


def render_lessons(catalog: dict[str, Any], weeks: list[Week]) -> str:
    season = catalog.get("season_title") or "Season"
    rows = []
    for week in weeks:
        for hazard in unhandled_hazards(week):
            threatens = ", ".join(hazard.get("threatens") or []) or "—"
            rows.append(
                "<tr>"
                f'<td><a href="{week.href}results.html">{esc(week.dirname)}</a></td>'
                f"<td>{esc(week.title)}</td>"
                f"<td><code>{esc(hazard.get('key'))}</code><div class='muted'>{esc(hazard.get('label'))}</div></td>"
                f"<td>{esc(num(hazard.get('survived_pct'), 1))}%</td>"
                f"<td>{esc(threatens)}</td>"
                f"<td>{esc(hazard.get('why') or '—')}</td>"
                "</tr>"
            )
    table = (
        "<table><thead><tr><th>Week</th><th>Challenge</th><th>Hazard</th>"
        "<th>Survived</th><th>Threatens</th><th>Why it matters</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        if rows
        else "<p class='muted'>No scored hazard data is archived yet.</p>"
    )
    body = f"""
    <header class="hero compact">
      <p class="eyebrow">Cross-week review</p>
      <h1>Lessons learned</h1>
      <p class="lede">Hazards the platform marked unhandled on scored weeks, lowest survival first within each reveal. Use this as a checklist before the next freeze.</p>
    </header>
    <section class="panel table-wrap">
      {table}
    </section>
    """
    return page_shell(
        title=f"Lessons learned · {season}",
        body=body,
        depth=0,
        current="lessons",
        weeks=weeks,
        season_title=season,
    )


def week_subnav(week: Week, current: str) -> str:
    items = [
        ("index.html", "Overview", "overview"),
        ("brief.html", "Brief", "brief"),
        ("notes.html", "Notes", "notes"),
        ("solution.html", "Solution", "solution"),
        ("results.html", "Results", "results"),
    ]
    links = []
    for href, label, key in items:
        cls = "is-current" if current == key else ""
        links.append(f'<a class="{cls}" href="{href}">{label}</a>')
    return f'<nav class="subnav" aria-label="{esc(week.title)} pages">{"".join(links)}</nav>'


def week_header(week: Week) -> str:
    rank = (
        f"{week.rank} / {week.participants}"
        if week.rank and week.participants
        else "—"
    )
    return f"""
    <header class="hero compact">
      <p class="eyebrow">{esc(week.dirname)}</p>
      <h1>{esc(week.title)}</h1>
      <p class="lede">{esc(week.tagline)}</p>
      <div class="chip-row">
        {chip(week.shape, "shape")}
        {chip("Solved on platform" if week.solved else "Practice archive", "ok" if week.solved else "muted")}
        {chip(week.challenge.get("status") or week.catalog.get("platform_status") or "archived")}
      </div>
    </header>
    <section class="metrics">
      {metric("Score", pct(week.score) if week.score is not None else "—")}
      {metric("Rank", rank)}
      {metric("Work", str(week.catalog.get("work") or week.result.get("work") or "—"))}
      {metric("Runtime", f"{week.catalog.get('runtime_s') or week.result.get('runtime_s') or '—'}s" if (week.catalog.get("runtime_s") or week.result.get("runtime_s")) else "—")}
    </section>
    """


def schema_table(columns: list[dict[str, Any]], *, output: bool = False) -> str:
    if not columns:
        return ""
    headers = ["Column", "Type", "Notes"]
    if output:
        headers = ["Column", "Type", "Key", "Null", "Requirements"]
    head = "".join(f"<th>{h}</th>" for h in headers)
    rows = []
    for col in columns:
        notes = col.get("requirements") or col.get("notes") or []
        if isinstance(notes, str):
            notes = [notes]
        note_html = "<br>".join(esc(n) for n in notes) or "—"
        if output:
            rows.append(
                "<tr>"
                f"<td><code>{esc(col.get('name'))}</code></td>"
                f"<td>{esc(col.get('sql_type') or col.get('type'))}</td>"
                f"<td>{'yes' if col.get('key') else '—'}</td>"
                f"<td>{'yes' if col.get('nullable') else 'no'}</td>"
                f"<td>{note_html}</td>"
                "</tr>"
            )
        else:
            rows.append(
                "<tr>"
                f"<td><code>{esc(col.get('name'))}</code></td>"
                f"<td>{esc(col.get('type') or col.get('sql_type'))}</td>"
                f"<td>{note_html}</td>"
                "</tr>"
            )
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def sample_table(headers: list[str], rows: list[Any], limit: int = 12) -> str:
    if not headers or not rows:
        return "<p class='muted'>No sample rows archived.</p>"
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body_rows = []
    for row in rows[:limit]:
        if isinstance(row, dict):
            values = [row.get(h) for h in headers]
        elif isinstance(row, (list, tuple)):
            values = list(row)
        else:
            values = [row]
        cells = "".join(f"<td>{esc(v)}</td>" for v in values)
        body_rows.append(f"<tr>{cells}</tr>")
    extra = (
        f"<p class='muted'>Showing {min(limit, len(rows))} of {len(rows)} sample rows.</p>"
        if len(rows) > limit
        else ""
    )
    return (
        f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body_rows)}</tbody></table></div>{extra}"
    )


def render_stream_sample(week: Week) -> str:
    sample = week.brief.get("sample") or []
    expected = week.brief.get("sample_expected") or []
    blocks = []
    if sample:
        if isinstance(sample[0], str):
            lines = "\n".join(sample)
        else:
            lines = "\n".join(json.dumps(item, ensure_ascii=False) for item in sample)
        blocks.append("<h3>Sample input</h3>" + highlight_code(lines, "python"))
    if expected:
        if isinstance(expected[0], dict):
            headers = list(expected[0].keys())
            blocks.append("<h3>Expected sample rows</h3>" + sample_table(headers, expected, limit=20))
        else:
            blocks.append("<h3>Expected sample rows</h3>" + highlight_code(json.dumps(expected, indent=2), "python"))
    return "\n".join(blocks)


def render_batch_sample(week: Week) -> str:
    blocks = []
    for table in week.brief.get("input_tables") or []:
        columns = table.get("columns") or []
        headers = [c.get("name") for c in columns]
        notes = table.get("notes") or []
        note_html = "".join(f"<li>{esc(n)}</li>" for n in notes)
        blocks.append(
            f"<h3>Raw table <code>{esc(table.get('name'))}</code></h3>"
            f"<p class='muted'>{esc(table.get('row_count') or '')} full rows"
            f"{' · keep last ' + str(table.get('keep_nights')) + ' nights' if table.get('keep_nights') else ''}</p>"
            f"{'<ul>' + note_html + '</ul>' if note_html else ''}"
            f"{schema_table(columns)}"
            f"{sample_table(headers, table.get('rows') or [])}"
        )
    expected = week.brief.get("sample_expected") or []
    output_schema = week.brief.get("output_schema") or []
    if expected:
        headers = [c.get("name") for c in output_schema] or (
            list(expected[0].keys()) if isinstance(expected[0], dict) else []
        )
        blocks.append("<h3>Expected sample output</h3>" + sample_table(headers, expected, limit=20))
    return "\n".join(blocks)


def render_overview(week: Week, weeks: list[Week], season: str) -> str:
    notes = week.brief.get("notes") or []
    note_list = "".join(f"<li>{esc(n)}</li>" for n in notes)
    rules = week.rules
    rule_bits = []
    if rules.get("stream_rows"):
        rule_bits.append(metric("Full-scale rows", num(rules.get("stream_rows"))))
    if rules.get("runtime_cap_s"):
        rule_bits.append(metric("Runtime cap", f"{rules.get('runtime_cap_s')}s"))
    if week.brief.get("hazard_classes"):
        rule_bits.append(metric("Hazard classes", str(week.brief.get("hazard_classes"))))
    takeaways = ""
    notes_md = read_text(week.path / "notes.md")
    match = re.search(r"## 5\. Key Takeaways\n(?P<body>.*)", notes_md, flags=re.DOTALL)
    if match:
        takeaways = f"<section class='panel'><h2>Key takeaways</h2>{render_markdown(match.group('body'))}</section>"
    body = f"""
    {week_header(week)}
    {week_subnav(week, "overview")}
    <section class="panel">
      <h2>Story</h2>
      <p>{esc(week.brief.get("story") or week.tagline)}</p>
      {f"<blockquote>{esc(week.brief.get('warning'))}</blockquote>" if week.brief.get("warning") else ""}
    </section>
    <section class="metrics">{''.join(rule_bits)}</section>
    <section class="panel">
      <h2>Contract notes</h2>
      {f"<ul>{note_list}</ul>" if note_list else "<p class='muted'>No brief notes archived.</p>"}
      <p>{esc(week.contract.get("calendar") or "")}</p>
    </section>
    {takeaways}
    <section class="panel">
      <h2>Open the week</h2>
      <div class="link-row">
        <a class="button" href="brief.html">Read the brief</a>
        <a class="button" href="notes.html">Read the notes</a>
        <a class="button" href="solution.html">Read the solution</a>
        <a class="button" href="results.html">Read the results</a>
      </div>
    </section>
    """
    return page_shell(
        title=f"{week.title} · {week.dirname}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def render_brief(week: Week, weeks: list[Week], season: str) -> str:
    input_schema = week.brief.get("input_schema") or []
    output_schema = week.brief.get("output_schema") or []
    sample_html = render_batch_sample(week) if week.shape == "batch" else render_stream_sample(week)
    challenge_md = read_text(week.path / "challenge.md")
    body = f"""
    {week_header(week)}
    {week_subnav(week, "brief")}
    <section class="panel">
      <h2>Output contract</h2>
      <p>{esc(week.contract.get("output_rule") or "")}</p>
      {schema_table(output_schema, output=True)}
    </section>
    {"<section class='panel'><h2>Input contract</h2>" + schema_table(input_schema) + "</section>" if input_schema else ""}
    <section class="panel">
      <h2>Sample</h2>
      <p class="muted">{esc(week.brief.get("sample_note") or week.contract.get("sample_rule") or "")}</p>
      {sample_html}
    </section>
    <section class="panel prose">
      <h2>Full brief</h2>
      {render_markdown(challenge_md)}
    </section>
    """
    return page_shell(
        title=f"Brief · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def render_notes(week: Week, weeks: list[Week], season: str) -> str:
    body = f"""
    {week_header(week)}
    {week_subnav(week, "notes")}
    <article class="panel prose">
      {render_markdown(read_text(week.path / "notes.md"))}
    </article>
    """
    return page_shell(
        title=f"Notes · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def render_solution(week: Week, weeks: list[Week], season: str) -> str:
    path = week.solution_path()
    if path is None:
        code_html = "<p class='muted'>No solution file archived.</p>"
        filename = "—"
        language = "python"
        code = ""
    else:
        filename = path.name
        language = "sql" if path.suffix == ".sql" else "python"
        code = read_text(path)
        code_html = highlight_code(code, language)
    starter = week.brief.get("starter_code") or ""
    body = f"""
    {week_header(week)}
    {week_subnav(week, "solution")}
    <section class="panel">
      <div class="panel-head">
        <h2>{esc(filename)}</h2>
        <button type="button" class="button copy" data-copy="solution-source">Copy code</button>
      </div>
      <p class="muted">{"Submitted solution archived from the platform run." if week.solved else "Starter or practice file. This week was not solved on the platform."}</p>
      <textarea id="solution-source" class="sr-only" readonly>{esc(code)}</textarea>
      {code_html}
    </section>
    {"<section class='panel'><h2>Starter</h2>" + highlight_code(starter, language) + "</section>" if starter else ""}
    """
    return page_shell(
        title=f"Solution · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def field_table(fields: list[dict[str, Any]]) -> str:
    if not fields:
        return "<p class='muted'>No per-field scores archived.</p>"
    rows = []
    for field in fields:
        possible = field.get("possible") or 0
        correct = field.get("correct") or 0
        accuracy = (correct / possible) if possible else None
        rows.append(
            "<tr>"
            f"<td><code>{esc(field.get('name'))}</code></td>"
            f"<td>{esc(num(possible))}</td>"
            f"<td>{esc(num(correct))}</td>"
            f"<td>{esc(num(field.get('wrong')))}</td>"
            f"<td>{esc(num(field.get('missed')))}</td>"
            f"<td>{esc(pct(accuracy) if accuracy is not None else '—')}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        "<th>Field</th><th>Possible</th><th>Correct</th><th>Wrong</th><th>Missed</th><th>Accuracy</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def hazard_table(hazards: list[dict[str, Any]]) -> str:
    if not hazards:
        return "<p class='muted'>No hazard reveal is archived for this week.</p>"
    ordered = sorted(
        hazards,
        key=lambda h: (
            h.get("handled") is True,
            h.get("survived_pct") is None,
            h.get("survived_pct") or 0,
        ),
    )
    rows = []
    for hazard in ordered:
        handled = hazard.get("handled")
        handled_label = "yes" if handled is True else "no" if handled is False else "—"
        threatens = ", ".join(hazard.get("threatens") or []) or "—"
        rows.append(
            "<tr>"
            f"<td><code>{esc(hazard.get('key'))}</code><div class='muted'>{esc(hazard.get('label'))}</div></td>"
            f"<td>{esc(num(hazard.get('rate_pct'), 1))}%</td>"
            f"<td>{esc(num(hazard.get('records')))}</td>"
            f"<td>{esc(num(hazard.get('survived_pct'), 1))}%</td>"
            f"<td>{esc(handled_label)}</td>"
            f"<td>{esc(threatens)}</td>"
            f"<td>{esc(hazard.get('why') or '—')}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        "<th>Hazard</th><th>Rate</th><th>Records</th><th>Survived</th><th>Handled</th><th>Threatens</th><th>Why</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def render_results(week: Week, weeks: list[Week], season: str) -> str:
    result = week.result
    submissions = week.status.get("submissions") or []
    if not week.status.get("submitted"):
        summary = "<p>This week was archived for offline practice. There is no platform score.</p>"
        details = ""
    elif not result:
        summary = "<p>A submission exists, but the scored result is not archived yet.</p>"
        details = ""
    else:
        summary = f"""
        <section class="metrics">
          {metric("Score", pct(result.get("score")))}
          {metric("Points", f"{num(result.get('points'))} / {num(result.get('possible'))}")}
          {metric("Keys matched", f"{num(result.get('keys_matched'))} / {num(result.get('keys_total'))}")}
          {metric("Spurious / duplicate", f"{num(result.get('rows_spurious'))} / {num(result.get('rows_duplicate'))}")}
        </section>
        """
        details = f"""
        <section class="panel">
          <h2>Field accuracy</h2>
          {field_table(result.get("fields") or [])}
        </section>
        <section class="panel">
          <h2>Hazard reveal</h2>
          {hazard_table(result.get("hazards") or [])}
        </section>
        """
    sub_rows = []
    for sub in submissions:
        sub_rows.append(
            "<tr>"
            f"<td>{esc(sub.get('submission_id'))}</td>"
            f"<td>{esc(sub.get('submitted_at'))}</td>"
            f"<td>{esc(sub.get('sanity_status'))}</td>"
            f"<td>{esc(sub.get('statements'))}</td>"
            f"<td>{'yes' if sub.get('counts_for_run') else 'no'}</td>"
            "</tr>"
        )
    submissions_html = (
        '<div class="table-wrap"><table><thead><tr>'
        "<th>ID</th><th>Submitted</th><th>Sanity</th><th>Work</th><th>Counted</th>"
        f"</tr></thead><tbody>{''.join(sub_rows)}</tbody></table></div>"
        if sub_rows
        else "<p class='muted'>No submissions archived.</p>"
    )
    body = f"""
    {week_header(week)}
    {week_subnav(week, "results")}
    {summary}
    {details}
    <section class="panel">
      <h2>Submissions</h2>
      {submissions_html}
    </section>
    """
    return page_shell(
        title=f"Results · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def render_404(weeks: list[Week], season: str) -> str:
    root = site_root()
    body = f"""
    <header class="hero compact">
      <p class="eyebrow">Missing page</p>
      <h1>That page is not in the archive</h1>
      <p class="lede"><a href="{root}index.html">Return to the season overview</a>.</p>
    </header>
    """
    return page_shell(
        title="Not found · DataDriven Weekly archive",
        body=body,
        depth=0,
        current="",
        weeks=weeks,
        season_title=season,
        root=root,
    )


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build(out_dir: Path = DEFAULT_OUT) -> Path:
    catalog, weeks = load_weeks()
    season = catalog.get("season_title") or "Season"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    assets = out_dir / "assets"
    assets.mkdir()
    shutil.copy2(STATIC_DIR / "style.css", assets / "style.css")
    shutil.copy2(STATIC_DIR / "app.js", assets / "app.js")
    pygments_css = HtmlFormatter(style="friendly").get_style_defs(".codehilite")
    write(assets / "pygments.css", pygments_css)

    write(out_dir / "index.html", render_home(catalog, weeks))
    write(out_dir / "lessons.html", render_lessons(catalog, weeks))
    write(out_dir / "404.html", render_404(weeks, season))
    write(out_dir / ".nojekyll", "")

    for week in weeks:
        dest = out_dir / "weeks" / week.dirname
        write(dest / "index.html", render_overview(week, weeks, season))
        write(dest / "brief.html", render_brief(week, weeks, season))
        write(dest / "notes.html", render_notes(week, weeks, season))
        write(dest / "solution.html", render_solution(week, weeks, season))
        write(dest / "results.html", render_results(week, weeks, season))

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
